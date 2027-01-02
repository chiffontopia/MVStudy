"""Account for each actual model request without a provider-specific tokenizer."""

import json
import logging
import re


LIMITS = {"rules": 2500, "summary": 1000, "recent": 4000, "dictionary": 2000, "course": 3000, "experiment": 2000}
TERMS = re.compile(r"[A-Za-z0-9_]+|\s+|.", re.DOTALL)
log = logging.getLogger(__name__)


def estimate(text):
    # Approximate: one unit per four ASCII letters/digits/spaces, one per ASCII
    # punctuation, 1.5 per CJK ideograph and two per other non-ASCII character.
    halves = 0
    for word in TERMS.findall(text):
        if word.isascii():
            halves += 2 * ((len(word) + 3) // 4)
        else:
            halves += sum(3 if "\u3400" <= char <= "\u9fff" else 4 for char in word)
    return (halves + 1) // 2


def message_units(text):
    return 6 + estimate(text)  # Role and message boundaries.


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def mapping_message(role, groups):
    counts = {"rules": 7}  # Outer object, role and boundaries.
    parts = []
    for category, fields in groups:
        if fields:
            part = json_text(fields)[1:-1]
            counts[category] = counts.get(category, 0) + estimate(part) + 1
            parts.append(part)
    return {"role": role, "content": "{" + ",".join(parts) + "}"}, counts


def usage(purpose, instructions, messages, counts, output_tokens):
    counts = {key: counts.get(key, 0) for key in [*LIMITS, "question"]}
    counts["rules"] += message_units(instructions)
    if any(counts[key] > limit for key, limit in LIMITS.items()):
        raise ValueError("A model input category exceeds its estimated budget")
    input_units = message_units(instructions) + sum(message_units(message["content"]) for message in messages)
    log.info("G3 %s estimated input=%d rules=%d summary=%d recent=%d dictionary=%d course=%d experiment=%d "
             "question=%d reserved_output=%d", purpose, input_units, *counts.values(), output_tokens)
