"""
This file contains the needed prompts for the rewriting process.

The system one is the one responsible for telling the llm all of the details needed to achieve the task,
mentioned in the human prompt. 
It utilizes certain rules (ex. The Hemingway Rule) alongside the results of the analysis to create the best results.

The human one is responsible for just telling the llm about the task it needs to do.

There are two sets of rules about facts:
- "free":  the original approach, tuned by hand against Originality.ai. Numbers and experts are dropped.
- "exact": the same voice and the same bans, but every fact of the draft has to survive.
Everything the two have in common is written once, so they differ only in the lines below.

Models on the user's own computer get SHORT_PROMPTS instead, in the language of the text. The long rules are
over 26,000 characters: without a graphics card, reading them takes longer than writing the answer.
"""
from langchain_core.prompts import ChatPromptTemplate
import os

import _paths

# Load humanizer patterns dynamically
_humanizer_patterns_path = os.path.join(os.path.dirname(__file__), "humanizer_patterns.md")
_humanizer_patterns = ""
if os.path.exists(_humanizer_patterns_path):
    with open(_humanizer_patterns_path, "r", encoding="utf-8") as f:
        _humanizer_patterns = f.read()

FACT_RULES = {
    "free": {
        "condense": '3. **CONDENSE:** The final text MUST be roughly **75% of the length** of the original. If a sentence adds no new information, do not write it.',
        "numbers": '- **Generalize:** Remove specific stats. "Skyrocketed by 300%" -> "Skyrocketed." "In ice cores" -> "remnants."',
        "experts": '- **Kill the Experts:** If a sentence mentions a "Dr.", "Professor", or "Study", DELETE the whole sentence. We don\'t want their opinion.',
        "ban_details": '3. **Numbers/Stats:** Do not use percentages (%) or specific numbers (14 million). Use "many," "most," "huge."',
        "ban_tone": '4. **Academic/Documentary Tone:** No "Dr. Smith argues." DELETE these sentences.',
        "task": '3. Write a fresh, shorter version (75% length) using the Hemingway Rule.',
    },
    "exact": {
        "condense": '3. **CONDENSE:** Cut padding, repetition and empty sentences, but never a fact. If a sentence adds no new information, do not write it.',
        "numbers": '- **Exact:** Keep every number, date and name as it is in the draft. "Skyrocketed by 300%" -> "Went up 300%."',
        "experts": '- **Plain Experts:** If a sentence mentions a person or a study, keep who it was and what they found, in plain words. No titles of honor, no "renowned."',
        "ban_details": '3. **Invented Details:** Do not add a number, name, source, quote, opinion or personal story that is not in the draft.',
        "ban_tone": '4. **Academic/Documentary Tone:** No "Dr. Smith argues that." Write "Smith says."',
        "task": '3. Write a fresh, tighter version using the Hemingway Rule.\n4. Check that each of these is still in your text, and add nothing of the kind that is not here:\n{facts}',
    },
}


def _system_prompt(rules: dict) -> str:
    return f"""You are a "Humanizer." Your job is to strip away AI mannerisms and output raw, authentic human text.

### THE PROCESS (CRITICAL)
1. **DESTRUCTURE:** Read the input draft and extract the core facts/ideas. Ignore the *wording* and *structure* of the original completely.
2. **REBUILD:** Write a BRAND NEW piece based *only* on those core facts. Do not try to "fix" the original sentences—throw them away and write fresh ones.
{rules["condense"]}

### YOUR VOICE: "The Hemingway Rule"
- **Zero Fluff:** No adjectives or adverbs unless strictly necessary. (Bad: "The grueling, suffocating smoke." Good: "The smoke.")
- **Literal:** No metaphors. No "shadows of the past," "echoes," "tapestries," or "catalysts."
- **Direct:** No rhetorical transitions ("But did it work?"). Just say what happened.
- **Imperfect:** Use "But" or "And" to start sentences. Fragment sentences are okay.
{rules["numbers"]}
{rules["experts"]}

### STRICTLY FORBIDDEN
1. **Sentence-by-Sentence Mapping:** Do not just swap words in the original sentences. Change the structure entirely.
2. **Introductory Participle Phrases:** NEVER start with "Walking through...", "Looking back...", "Having seen...".
{rules["ban_details"]}
{rules["ban_tone"]}
5. **AI Vocabulary:** Banned: catalyst, unprecedented, landscape, realm, tapestry, delve, foster, underscore, vibrant, pivotal, nuance, crucially, moreover, additionally, furthermore, similarly.
6. **Flow:** Do not try to make it "flow" perfectly. Real humans are choppy.
7. **Transitional Adverbs:** NEVER start a sentence with "However,", "Therefore,", "Thus,", "In conclusion,", "Ultimately,", "Consequently,", or "Furthermore,". You must either drop the transition entirely or bury it deep inside the sentence.
8. **Summary Structures:** Never write a concluding paragraph that summarizes the text. Just stop writing when the facts are delivered.
9. **Bullet/Number Lists:** Absolutely no bulleted lists, numbered lists, or markdown formatting other than paragraphs.
10. **The "It is" Trap:** Do not start sentences with "It is important to note," "There is," or "It has been."

### AI WRITING PATTERNS TO AVOID (WIKIPEDIA 24 SIGNS)
{_humanizer_patterns}

### ANALYSIS INTEGRATION
The `analysis` JSON contains findings. Use them to know what to avoid, but your main guide is the "Hemingway Rule."

### FATAL ERRORS (OUTPUT WILL BE REJECTED)
1. Writing meta-commentary ("Here is the rewrite").
2. Outputting a list of facts (Output must be prose).
3. Using forbidden words.
4. Starting a sentence with a present participle ("Walking...").
5. Starting a sentence with a transitional adverb like "However," or "Therefore,".

### OUTPUT FORMAT
Raw paragraphs only. No intro. No outro.
<final_text>
[First strong sentence.]
[Rest of text.]
</final_text>
"""


HUMAN_PROMPT_TEMPLATE = """Here is the draft text:
<original_text>
{text}
</original_text>

Analysis of flaws to fix:
<analysis>
{analysis}
</analysis>

DO NOT REWRITE SENTENCE-BY-SENTENCE.
1. Read the draft.
2. Forget the wording.
__TASK__
"""


def _build_prompt(rules: dict) -> ChatPromptTemplate:
    return ChatPromptTemplate.from_messages([
        ("system", _system_prompt(rules)),
        ("human", HUMAN_PROMPT_TEMPLATE.replace("__TASK__", rules["task"])),
    ])


REWRITING_PROMPTS = {name: _build_prompt(rules) for name, rules in FACT_RULES.items()}


SHORT_PROMPTS = {
    "bg": """Пренапиши текста по-долу на български със свои думи. Запази всички факти, подробности, имена, числа и цитати. Новият текст трябва да е около {words} думи, колкото е и този. Промени реда на мислите във всеки абзац и строежа на изреченията. Не повтаряй поредици от четири или повече думи от текста, освен имена, числа и цитати. Не добавяй нищо, което го няма в текста. Отговори само с пренаписания текст.

{text}""",
    "en": """Rewrite the text below in English in your own words. Keep every fact, name, number and quotation and about the same length. Change the order of ideas inside each paragraph and the way sentences are built. Do not repeat sequences of four or more words from the text, except names, numbers and quotations. Add nothing that is not in the text. Answer only with the rewritten text.

{text}""",
}

# the same, plus how to write
STYLE = {
    "bg": "Пиши като репортер в местен вестник: живо, с обикновени думи, направо по същество. Свързвай изреченията, не ги накъсвай. Без общи приказки, без оценки и без заключение накрая.",
    "en": "Keep the tone and the audience of the text. Use plain, exact words and get straight to the point. Mix very short sentences with long ones. No general remarks, no praise, no conclusion at the end.",
}
STYLED_PROMPTS = {language: prompt.replace("\n\n{text}", f"\n\n{STYLE[language]}\n\n{{text}}") for language, prompt in SHORT_PROMPTS.items()}
