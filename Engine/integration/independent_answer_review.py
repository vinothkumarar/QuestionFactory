"""Independent AI review gate for generated multiple-choice questions.

This is a second model assessment, not formal mathematical proof.
Fail closed on malformed, uncertain or inconsistent reviews.
"""
import json
import re
from Engine.integration.biology_neet_profile import biology_neet_context


def verify_questions(client, questions, subject, chapter, subtopic, model="gpt-5", *, subtopic_code="", difficulty=""):
    if not questions:
        raise ValueError("Cannot review an empty question batch")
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
        + "\nReturn ONLY a JSON array with exactly one item per input question, "
        "in order. Each item must contain verdict ('pass' or 'fail'), "
        "computed_answer (string), and reason (string). "
        "Pass only when independently computed answer agrees with the keyed "
        "option AND the explanation is mathematically and physically consistent, "
        "all essential assumptions are justified, and the conclusions are supported "
        "by the supplied evidence. If any assumption fails, verdict must be fail; "
        "name the precise assumption or unjustified inference in reason."
    )
    if str(subject).strip().casefold() == "biology":
        prompt += "\n" + " BIOLOGY / NEET academic profile (apply only to Biology; this overrides generic mathematical examples, not the quality requirements): use the exact canonical subtopic and established NCERT Class XI/XII syllabus-level biology, without pretending a textbook passage has been fetched or verified. S1: factual recall, terminology, direct identification or direct concept; S2: compare, classify, connect structure/function or explain a standard mechanism; S3: evaluate multiple statements, interpret defined data, sequence mechanisms, apply inheritance or synthesize related facts; S4: genuinely demanding inference from in-scope evidence, unfamiliar but syllabus-level scenarios, complex mechanism or genetic reasoning. Difficulty depends on reasoning, not length, number of statements or format. Search for meaningful direct MCQ, statement evaluation, assertion/reason, matching, sequence, fill/incorrect selection, and appropriate diagram/data interpretation patterns, only where academically justified. All assessed answers must remain four-option single-best-choice. Do not force numerical calculations, artificial S4, or advanced university knowledge. Distinguish biological facts, conditions and exceptions precisely; no invented facts or purported NCERT quotes. For a genuinely image-dependent possibility, record it as a separate coverage gap needing a verified visual asset; do not manufacture a text-only surrogate or reference a missing figure. Preserve text-only graph/table interpretations when all required data are given explicitly. Biology quality gate: never describe growth or reproduction as universal defining properties of individual living organisms; distinguish dormancy, sterility, external accretion, cell-free metabolic reactions and host-dependent acellular viruses. Do not confuse individual response with inherited evolutionary adaptation. For heart conduction, P wave is atrial depolarization; PR interval includes atrial-to-ventricular conduction and AV nodal delay, not AV delay alone; use supplied simplified physiological assumptions, avoid clinical ECG diagnoses, multi-lead analysis, pharmacology or unsupported escape-rhythm predictions. For genetics, state complete dominance, independent assortment where relevant, equal segregation and random fertilisation, and distinguish filial generations from generic offspring. S4 may use inverse inference, conditional probability, constrained scenarios or evidence integration within the named ST; never import linkage, pedigrees, epistasis or clinical material belonging to sibling STs merely to create S4. Check semantic sibling overlap, not just literal matching; keep directly assessed biological reasoning within the ST. If no defensible S4 exists, explicitly record not justified instead of requiring it. Never convert an image-dependent task into a misleading text-only one; verified original diagram templates must be linked and independently checked before publication." + "\nIndependent Biology QA: the mathematical/physical examples above are not mandatory. Resolve every statement, matching pair, sequence and assertion/reason relation independently. Check all distractors for biological plausibility and single-best uniqueness; verify the keyed explanation and biological conditions, exceptions and terminology. Reject any missing visual needed to solve the question; reject unsupported data or alleged textbook-verification claims.\n"
        prompt += biology_neet_context(subtopic_code) + "\nAssigned difficulty: " + str(difficulty or "not supplied") + ". If supplied, reject if the actual reasoning is misclassified. Return computed_answer as the single option letter A, B, C or D (not the answer text). Reject if NEET core depends on outside facts; do not mark a question as verified against an unseen textbook."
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
        if str(subject).strip().casefold() == "biology" and item["verdict"] == "pass":
            computed = item["computed_answer"].strip().upper()
            if computed not in ("A","B","C","D") or computed != str(questions[i-1]["correct_option"]).strip().upper():
                raise RuntimeError(f"Independent Biology option mismatch for question {i}")
        if item["verdict"] != "pass":
            raise RuntimeError(f"Independent review rejected question {i}: {item['reason']}")
    return results

