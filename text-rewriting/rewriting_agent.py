"""
This file is responsible for the actual rewriting of the text.
Firstly it initializes the LLM and creates a chain of events.
That chain being to first get the prompt and then give it to the LLM.
There is a safety measure against infinite loading which is to stop the rewriting process
after 3 failed attempts. An attempt is repeated only while nothing has reached the user yet,
because a second attempt writes a different text and the two cannot be joined.

Then the rewriting process starts.
In the prompts.py file I have explicitly asked the llm to wrap its output inside <final_text> tags which keeps
the generic "Sure! Here is..." message out of what the user sees for a professional look.

The stream_rewrite function is the one responsible for yielding the output of the LLM in chunks.
It uses a buffer to store the output of the LLM and yields it as soon as it is safely confirmed
to be part of the final text (maintaining a small buffer to handle the closing tag).
This is used with the purpose to show the user, the text is being rewritten in real time,
rather than a lengthy loading screen.
"""

import asyncio
import json
import traceback
import re

import _paths  # noqa: E402 — centralised path setup

import llm_info
from fact_guard import compare_facts, extract_facts
from output_cleaner import strip_commentary
from prompts import REWRITING_PROMPTS

MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1
NO_ANSWER = "The language model did not return a text. Please try again later."


class RewriteError(Exception):
    """The rewrite failed. The message is meant for the user."""


class RewritingAgent:

    def __init__(self):
        self.llm = llm_info.llm
        self.chains = {name: prompt | self.llm for name, prompt in REWRITING_PROMPTS.items()}

    async def stream_rewrite(self, text: str, analysis: dict, facts: str = "free"):
        """`facts` chooses the rules: "free" may drop them, "exact" has to keep them (see prompts.py)."""
        inputs = {"text": text, "analysis": json.dumps(analysis, indent=2)}
        if facts == "exact":
            yield await self._rewrite_exactly(text, inputs)
            return

        # LangChain's with_retry() does not cover astream(), so the attempts are counted here
        for attempt in range(1, MAX_ATTEMPTS + 1):
            has_yielded_content = False
            try:
                async for chunk in self._stream_once(self.chains[facts], inputs):
                    has_yielded_content = True
                    yield chunk
            except Exception as e:
                print(f"Streaming error (attempt {attempt}): {e}")
                traceback.print_exc()
                if has_yielded_content:
                    raise RewriteError("The rewrite was interrupted, so the text is incomplete. Please try again.") from e
            if has_yielded_content:
                return
            if attempt < MAX_ATTEMPTS:
                await asyncio.sleep(RETRY_DELAY_SECONDS * attempt)

        raise RewriteError(NO_ANSWER)

    async def _rewrite_exactly(self, text: str, inputs: dict) -> str:
        """
        Write, compare the facts, and write again while some are missing. The most faithful attempt wins.

        The prompt alone is not enough. In our test (docs/obosnovka-na-popravkite.md) it kept 85% of the
        facts, and 96% together with this check, at an average cost of 1.6 attempts. The price is that
        the text cannot be shown while it is being written, because it may still be replaced.
        """
        found = await asyncio.to_thread(extract_facts, text)
        inputs = {**inputs, "facts": "\n".join(f"- {fact.text}" for fact in found) or "- (none)"}

        best, best_loss = None, None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                answer = "".join([chunk async for chunk in self._stream_once(self.chains["exact"], inputs)])
            except Exception as e:
                print(f"Rewriting error (attempt {attempt}): {e}")
                traceback.print_exc()
                answer = ""

            rewrite = strip_commentary(answer)
            if rewrite:
                report = await asyncio.to_thread(compare_facts, text, rewrite)
                loss = (len(report["missing"]), len(report["added"]))
                if best is None or loss < best_loss:
                    best, best_loss = rewrite, loss
                if not report["missing"]:
                    break
            elif attempt < MAX_ATTEMPTS:
                await asyncio.sleep(RETRY_DELAY_SECONDS * attempt)

        if best is None:
            raise RewriteError(NO_ANSWER)
        return best

    async def _stream_once(self, chain, inputs: dict):
        buffer = ""
        found_start_tag = False
        start_tag = "<final_text>"
        end_tag = "</final_text>"
        
        async for chunk in chain.astream(inputs):
            if chunk is not None and chunk.content is not None:
                if isinstance(chunk.content, str) and chunk.content:
                    
                    buffer += chunk.content
                    
                    if not found_start_tag:
                        start_match = re.search(re.escape(start_tag), buffer)
                        if start_match:
                            found_start_tag = True
                            buffer = buffer[start_match.end():]
                        # if >100 chars arrived without a start tag, assume none was sent
                        elif len(buffer) > 100:
                            found_start_tag = True
                            buffer = buffer.lstrip()
                    
                    if found_start_tag:
                        end_match = re.search(re.escape(end_tag), buffer)
                        if end_match:
                            final_chunk = buffer[:end_match.start()]
                            if final_chunk:
                                yield final_chunk
                            return
                        
                        # keep a small buffer at the end so we don't accidentally yield part of </final_text>
                        safe_threshold = len(end_tag) + 5
                        if len(buffer) > safe_threshold:
                            to_yield = buffer[:-safe_threshold]
                            buffer = buffer[-safe_threshold:]
                            if to_yield:
                                yield to_yield

        # a short answer without tags ends up here too
        buffer = buffer if found_start_tag else buffer.strip()
        if buffer:
            end_match = re.search(re.escape(end_tag), buffer)
            if end_match:
                yield buffer[:end_match.start()]
            else:
                yield buffer


rewriting_agent = RewritingAgent()
