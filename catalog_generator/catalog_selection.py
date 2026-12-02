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
