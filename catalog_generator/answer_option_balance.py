"""Credit-free MCQ option placement after academic review.

The correct answer's text is never edited: only the four labeled options and
correct_option move. Counts come from existing ACTIVE questions for the same
canonical subtopic, so one-question AUTO batches do not all default to A.
"""
from collections import Counter
from hashlib import sha256

LETTERS = "ABCD"


def balance_answer_position(question, counts):
    """Mutate a structurally valid candidate in place; return old/new key.

    Fails closed on invalid/mismatched answer. Deterministic tie-breaking is
    derived from the stem (not from a fixed A-first sort order). The same
    permutation is stable for retries and adds no AI cost.
    """
    key = str(question.get("correct_option", "")).strip().upper()
    if key not in LETTERS:
        raise ValueError("Correct key must be A, B, C or D")
    options = [question.get("option_" + letter.lower()) for letter in LETTERS]
    if any(not isinstance(v, str) or not v.strip() for v in options):
        raise ValueError("Each option must be nonempty text")
    if len({v.strip().casefold() for v in options}) != 4:
        raise ValueError("Options must be distinct")
    answer = question.get("answer")
    if not isinstance(answer, str) or answer.strip() != options[LETTERS.index(key)].strip():
        raise ValueError("Answer text does not match original correct option")

    # Least-used answer letter across the live canonical subtopic. Cryptographic
    # hash breaks ties without predictable A/B-first output.
    stem = str(question.get("question_text", ""))
    ordered = sorted(LETTERS, key=lambda letter: (
        int(counts.get(letter, 0)),
        sha256((stem + "|correct-position|" + letter).encode("utf-8")).digest(),
    ))
    chosen = ordered[0]
    source = list(options)
    old_index, new_index = LETTERS.index(key), LETTERS.index(chosen)
    source[old_index], source[new_index] = source[new_index], source[old_index]
    for letter, value in zip(LETTERS.lower(), source):
        question["option_" + letter] = value
    question["correct_option"] = chosen
    if question["answer"].strip() != question["option_" + chosen.lower()].strip():
        raise AssertionError("Correct answer text changed during option balancing")
    counts[chosen] += 1
    return {"from": key, "to": chosen}
