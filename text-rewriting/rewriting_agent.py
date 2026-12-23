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
from prompts import rewriting_prompt

MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1


class RewriteError(Exception):
    """The rewrite failed. The message is meant for the user."""


class RewritingAgent:

    def __init__(self):
        self.llm = llm_info.llm
        self.chain = rewriting_prompt | self.llm

    async def stream_rewrite(self, text: str, analysis: dict):
        # LangChain's with_retry() does not cover astream(), so the attempts are counted here
        for attempt in range(1, MAX_ATTEMPTS + 1):
            has_yielded_content = False
            try:
                async for chunk in self._stream_once(text, analysis):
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

        raise RewriteError("The language model did not return a text. Please try again later.")

    async def _stream_once(self, text: str, analysis: dict):
        buffer = ""
        found_start_tag = False
        start_tag = "<final_text>"
        end_tag = "</final_text>"
        
        analysis_str = json.dumps(analysis, indent=2)
        
        async for chunk in self.chain.astream({
            "text": text,
            "analysis": analysis_str
        }):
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
