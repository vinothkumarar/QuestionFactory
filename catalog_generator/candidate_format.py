"""Safe formatting of Question Factory reasoning metadata.

Only normalize explanatory metadata; never modify question text, options,
answers, or mathematical assertions to force a candidate through validation.
"""
import json

REQUIRED_FIELDS = (
    "question_text", "option_a", "option_b", "option_c", "option_d",
    "correct_option", "answer", "explanation", "concept_tested",
    "concept_definition", "question_pattern", "question_archetype",
    "possibility_givens", "possibility_unknown", "possibility_reasoning_steps",
)


def normalize_reasoning_metadata(question):
    if not isinstance(question, dict):
        return question
    # Convert well-formed structured explanatory fields to nonempty strings.
    # Retain the original meaning and ordering; do not invent missing content.
    for field in ("possibility_givens", "possibility_reasoning_steps"):
        value = question.get(field)
        if isinstance(value, dict) and value:
            question[field] = json.dumps(value, ensure_ascii=False, sort_keys=True)
        elif isinstance(value, list) and value and all(
            isinstance(x, str) and x.strip() for x in value
        ):
            question[field] = "\n".join(
                f"{index}. {step.strip()}" for index, step in enumerate(value, 1)
            )
    return question


def missing_or_invalid_fields(question):
    if not isinstance(question, dict):
        return ["candidate (expected JSON object)"]
    return [
        field for field in REQUIRED_FIELDS
        if not isinstance(question.get(field), str) or not question[field].strip()
    ]


def option_errors(question):
    if not isinstance(question, dict):
        return ["candidate is not an object"]
    options = [question["option_" + letter] for letter in "abcd"]
    errors = []
    if len({value.strip().casefold() for value in options}) != 4:
        errors.append("options are repeated")
    key = question["correct_option"].strip().upper()
    if key not in ("A", "B", "C", "D"):
        errors.append("correct_option is not A/B/C/D")
    elif question["answer"].strip() != question["option_" + key.lower()].strip():
        errors.append("answer does not match selected option")
    return errors
