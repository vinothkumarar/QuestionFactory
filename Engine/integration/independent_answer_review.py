"""Independent AI review gate for generated multiple-choice questions.

This is a second model assessment, not formal mathematical proof.
Fail closed on malformed, uncertain or inconsistent reviews.
"""
import json
import re


def verify_questions(client, questions, subject, chapter, subtopic, model="gpt-5", requested_difficulty=None):
    if not questions:
        raise ValueError("Cannot review an empty question batch")
    if requested_difficulty is not None and requested_difficulty not in ("S1", "S2", "S3", "S4"):
        raise ValueError("Requested difficulty must be S1-S4")

    payload = [
        {key: q[key] for key in (
            "question_text", "option_a", "option_b", "option_c", "option_d",
            "correct_option", "answer", "explanation"
        )} for q in questions
    ]
    prompt = (
        "You are an independent academic QA reviewer. Solve EACH question from "
        "first principles, independently of its provided answer and explanation. "
        "Check arithmetic/algebra, interpretation, option uniqueness, answer-key "
        "correctness, and whether the explanation supports the answer. "
        "Critically verify the physical and mathematical assumptions: units, geometry, "
        "boundary conditions, idealizations, constitutive laws, and whether the "
        "stated assumptions are consistent with the formula and solution. "
        "For example, a quantity varying across a section cannot be called uniform "
        "without a justified approximation. Reject unsupported causal implications, "
        "unqualified predictions and generalizations that do not follow uniquely "
        "from the givens; especially where real-world behavior depends on material "
        "or conditions not stated. Do not infer unstated data or silently repair "
        "the problem. Require exactly one defensible answer, not merely the "
        "plausibility of the marked choice. "
        "Do not assume the supplied key is correct. If ambiguous, unanswerable, "
        "physically inconsistent, overclaimed, or uncertain, mark fail. Academic context: "
        + json.dumps({"subject": subject, "chapter": chapter, "subtopic": subtopic})
        + "\nQuestions: " + json.dumps(payload, ensure_ascii=False)
        + ((
            "\nAlso INDEPENDENTLY assess the actual reasoning difficulty rather than "
            "accepting the requested label. Requested level: " + requested_difficulty
            + ". Use S1 for direct single-inference application; S2 for standard linked "
            "steps; S3 for substantial advanced multi-step synthesis; S4 for non-routine "
            "insight or demanding integration. A long calculation, different numbers, "
            "new physical setting or impressive terminology alone do not establish S3/S4. "
            "For EACH question return assessed_difficulty (S1/S2/S3/S4), "
            "difficulty_reason (specific evidence about the reasoning required), and "
            "reasoning_depth (direct/linked/multistep/nonroutine). "
            "Judge the actual problem and its worked solution, not the apparent intention. "
            "Do not automatically elevate formula substitution to S3 or S4. "
            "The requested difficulty is an acceptance threshold, not a clue to the answer."
        ) if requested_difficulty else "")
        + "\nReturn ONLY a JSON array with exactly one item per input question, "
        "in order. Each item must contain verdict ('pass' or 'fail'), "
        "computed_answer (string), and reason (string). "
        "Pass only when independently computed answer agrees with the keyed "
        "option AND the explanation is mathematically and physically consistent, "
        "all essential assumptions are justified, and the conclusions are supported "
        "by the supplied evidence. If any assumption fails, verdict must be fail; "
        "name the precise assumption or unjustified inference in reason."
    )
    response = client.responses.create(model=model, input=prompt)
    raw = response.output_text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", raw)
    results = json.loads(raw)
    if not isinstance(results, list) or len(results) != len(questions):
        raise RuntimeError("Independent review returned invalid number of verdicts")
    for i, item in enumerate(results, 1):
        if not isinstance(item, dict) or item.get("verdict") not in ("pass", "fail"):
            raise RuntimeError(f"Independent review verdict {i} is invalid")
        if not isinstance(item.get("computed_answer"), str) or not item["computed_answer"].strip():
            raise RuntimeError(f"Independent review answer {i} is missing")
        if not isinstance(item.get("reason"), str) or not item["reason"].strip():
            raise RuntimeError(f"Independent review reasoning {i} is missing")
        if item["verdict"] != "pass":
            raise RuntimeError(f"Independent review rejected question {i}: {item['reason']}")
        if requested_difficulty:
            assessed = item.get("assessed_difficulty")
            depth = item.get("reasoning_depth")
            justification = item.get("difficulty_reason")
            if (assessed not in ("S1", "S2", "S3", "S4")
                    or depth not in ("direct", "linked", "multistep", "nonroutine")
                    or not isinstance(justification, str) or not justification.strip()):
                raise RuntimeError(f"Independent review returned incomplete difficulty assessment for question {i}")
            # A high requested label needs corresponding evidence. Retain the
            # candidate in the existing rejected queue rather than quietly
            # relabel it or spending credits on a separate review call.
            minimum_depth = {
                "S1": ("direct", "linked", "multistep", "nonroutine"),
                "S2": ("linked", "multistep", "nonroutine"),
                "S3": ("multistep", "nonroutine"),
                "S4": ("nonroutine",),
            }[requested_difficulty]
            if assessed != requested_difficulty or depth not in minimum_depth:
                raise RuntimeError(
                    f"Difficulty mismatch on question {i}: requested {requested_difficulty}, "
                    f"reviewer assessed {assessed} ({depth}): {justification[:250]}"
                )
    return results
