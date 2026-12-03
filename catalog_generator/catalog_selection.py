"""Catalog-specific selection to feed the existing Question Factory pilot.

No AI calls, writes, or new validation rules. The pilot remains responsible
for independent answer review, reasoning uniqueness, and persistence.
"""
import json
import re
from catalog_generator.catalog_reader import load_active_catalog

def build_catalog_guidance(subtopic_code, difficulty="S1"):
    if difficulty not in {"S1", "S2", "S3", "S4"}:
        raise ValueError("Difficulty must be S1–S4")
    row = load_active_catalog(subtopic_code)
    catalog = row["catalog"]
    choices = []
    for concept in catalog.get("concepts", []):
        for pattern in concept.get("patterns", []):
            # In the live CIRE schema, possibilities belong to the QP.
            # Archetypes are sibling descriptors, not possibility containers.
            archetypes = pattern.get("archetypes", [])
            for possibility in pattern.get("possibilities", []):
                choices.append({
                    "concept_id": concept.get("id"),
                    "concept": concept.get("name"),
                    "qp_id": pattern.get("id"),
                    "qp": pattern.get("description"),
                    "archetype_ids": [a.get("id") for a in archetypes],
                    "archetypes": [a.get("name") for a in archetypes],
                    "possibility_id": possibility.get("id"),
                    "givens": possibility.get("givens"),
                    "unknown": possibility.get("unknown"),
                    "reasoning_steps": possibility.get("reasoning_steps"),
                    "difficulty": possibility.get("difficulty"),
                    "status": possibility.get("status"),
                    "existing_question_codes": possibility.get("question_codes", []),
                })
    if not choices:
        raise ValueError("ACTIVE catalog contains no discoverable possibilities; inspect catalog schema")
    return {
        "subtopic_code": row["subtopic_code"],
        "difficulty": difficulty,
        "instruction": (
            "Use the following existing ACTIVE catalog possibilities as the "
            "generation blueprint. Preserve their intended reasoning, but "
            "do not merely change numbers or wording to claim uniqueness. "
            "All existing question validation, independent review, duplicate "
            "detection, and draft-publication rules still apply."
        ),
        "possibilities": choices,
    }

def prompt_suffix(guidance):
    return "\nACTIVE CATALOG GUIDANCE (do not regenerate catalog):\n" + json.dumps(guidance, ensure_ascii=False)

def select_targets(guidance, count):
    """Deterministic difficulty-matched target schedule. No writes or model calls."""
    choices = [p for p in guidance["possibilities"] if p.get("difficulty") == guidance["difficulty"] and len(p.get("archetype_ids", [])) == 1 and p.get("concept_id") and p.get("qp_id") and p.get("possibility_id") and p["archetype_ids"][0]]
    if not choices:
        raise ValueError("No ACTIVE catalog possibilities for requested difficulty")
    if not 1 <= count <= 20:
        raise ValueError("Question count must be 1-20")
    # Prefer distinct reasoning paths before reusing a target for larger requests.
    return [choices[i % len(choices)] for i in range(count)]


def check_target_identity(question, target):
    """Verify claimed IDs match a real existing catalog path, not hallucinated IDs."""
    expected = {
        "catalog_concept_id": target["concept_id"],
        "catalog_qp_id": target["qp_id"],
        "catalog_possibility_id": target["possibility_id"],
    }
    if len(target["archetype_ids"]) != 1:
        raise ValueError("Ambiguous archetype for target; cannot assign provenance")
    expected["catalog_archetype_id"] = target["archetype_ids"][0]
    return all(question.get(key) == value for key, value in expected.items())


def verify_target_semantics(client, question, target, model="gpt-5"):
    """Independent AI relevance check. A claimed catalog ID is not sufficient."""
    payload = {
        "catalog": {"concept":target["concept"],"qp":target["qp"],
                    "archetype":target["archetypes"],"givens":target["givens"],
                    "unknown":target["unknown"],"reasoning_steps":target["reasoning_steps"]},
        "question": {"text":question["question_text"],
                     "explanation":question["explanation"],
                     "question_pattern":question["question_pattern"]},
    }
    prompt = ("Independently decide whether the actual question and its solution "
              "use the SAME core givens-to-unknown reasoning pathway as the supplied "
              "catalog possibility. Different surface numbers, functions, or context "
              "are permitted; a different inference pathway is NOT. Reject when "
              "uncertain or when only the broad subject matches. "
              "Return ONLY JSON with verdict ('pass' or 'fail') and reason (string). "
              "Input: " + json.dumps(payload, ensure_ascii=False))
    response = client.responses.create(model=model, input=prompt)
    raw=response.output_text.strip()
    if raw.startswith("```"):
        raw=re.sub(r"^```(?:json)?\s*|\s*```$","",raw)
    result=json.loads(raw)
    if not isinstance(result,dict) or result.get("verdict") not in ("pass","fail") or not isinstance(result.get("reason"),str):
        raise ValueError("Invalid independent catalog relevance review")
    if result["verdict"] != "pass":
        raise ValueError("Catalog relevance rejected: " + result["reason"][:200])
    return result
