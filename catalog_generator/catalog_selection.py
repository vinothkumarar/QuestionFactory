"""Catalog-specific selection to feed the existing Question Factory pilot.

No AI calls, writes, or new validation rules. The pilot remains responsible
for independent answer review, reasoning uniqueness, and persistence.
"""
import json
import re
import os
import urllib.parse
import urllib.request
from collections import Counter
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
                # Zero-loss CIRE: retain historical possibilities in storage, but
                # exclude deterministically marked redundant paths from generation.
                if str(possibility.get("status", "generated")).lower() in {"redundant", "needs_correction", "invalid", "rejected", "blocked", "saturated", "disabled", "quarantined"}:
                    continue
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
        raise ValueError("Saved catalog contains no eligible possibilities; inspect catalog schema")
    return {
        "subtopic_code": row["subtopic_code"],
        "difficulty": difficulty,
        "saturation_status": catalog.get("_cire_review", {}).get("saturation_status", "open"),
        "academic_verified": catalog.get("_cire_review", {}).get("academic_verified") is True,
        "unexplored_reasoning": catalog.get("_cire_review", {}).get("coverage_assessment", {}).get("unexplored_reasoning", []),
        "instruction": (
            "Use the following eligible SAVED catalog possibilities as the "
            "generation blueprint. Preserve their intended reasoning, but "
            "do not merely change numbers or wording to claim uniqueness. "
            "All existing question validation, independent review, duplicate "
            "detection, and draft-publication rules still apply."
        ),
        "possibilities": choices,
    }

def prompt_suffix(guidance):
    return "\nSAVED CATALOG GUIDANCE (do not regenerate catalog):\n" + json.dumps(guidance, ensure_ascii=False)

def load_saved_catalog_coverage(subtopic_code, *, url=None, key=None):
    """Return saved question counts per possibility; read-only, fail closed."""
    url=(url or os.environ.get("SUPABASE_URL","")).rstrip("/")
    key=key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY","")
    if not url.startswith("https://") or not key:
        raise RuntimeError("Saved catalog coverage cannot be checked")
    counts=Counter()
    for page in range(100):
        query=urllib.parse.urlencode({
            "select":"possibility_id",
            "subtopic_code":"eq."+str(subtopic_code),
            "limit":"1000",
            "offset":str(page*1000),
        })
        request=urllib.request.Request(
            url+"/rest/v1/question_catalog_provenance?"+query,
            headers={"apikey":key,"Authorization":"Bearer "+key},
        )
        with urllib.request.urlopen(request,timeout=30) as response:
            rows=json.load(response)
        if not isinstance(rows,list):
            raise RuntimeError("Invalid catalog coverage response")
        for row in rows:
            if row.get("possibility_id"):
                counts[row["possibility_id"]]+=1
        if len(rows)<1000:
            return counts
    raise RuntimeError("Catalog coverage exceeds 100000 saved question mappings")


def assess_saturation(guidance, saved_counts):
    """Coverage alone NEVER proves reasoning-level saturation."""
    eligible=[p for p in guidance["possibilities"] if p.get("difficulty")==guidance["difficulty"]
              and len(p.get("archetype_ids",[]))==1]
    total=len(eligible)
    used=sum(1 for p in eligible if saved_counts.get(p["possibility_id"],0)>0)
    explicitly_saturated=str(guidance.get("saturation_status","open")).lower()=="saturated"
    # Treat explicit saturation as valid only with documented evidence.
    evidence_complete=(guidance.get("academic_verified") is True
        and not guidance.get("unexplored_reasoning")
        and used==total and total>0)
    if explicitly_saturated and evidence_complete:
        status="saturated"
    elif total and used==total:
        status="coverage_complete_review_required"
    else:
        status="open"
    return {"status":status,"difficulty":guidance["difficulty"],
        "possibilities":total,"covered":used,"uncovered":total-used,
        "saved_question_count":sum(saved_counts.get(p["possibility_id"],0) for p in eligible),
        "note":"Coverage is not proof of saturation; reasoning exhaustion needs reviewed evidence."}


def select_targets(guidance, count, saved_counts=None):
    """Prioritize least-used catalog possibilities, without regenerating the catalog."""
    if not 1<=count<=20:
        raise ValueError("Question count must be 1-20")
    choices=[p for p in guidance["possibilities"]
             if p.get("difficulty")==guidance["difficulty"]
             and len(p.get("archetype_ids",[]))==1
             and p.get("concept_id") and p.get("qp_id") and p.get("possibility_id")
             and p["archetype_ids"][0]]
    if not choices:
        raise ValueError("No eligible saved catalog possibilities for requested difficulty")
    counts=Counter(saved_counts or {})
    if assess_saturation(guidance,counts)["status"]=="saturated":
        raise ValueError("Subtopic difficulty explicitly marked SATURATED with evidence")
    selected=[]
    for _ in range(count):
        choice=min(enumerate(choices),key=lambda item:
            (counts.get(item[1]["possibility_id"],0),
             item[0]))[1]
        selected.append(choice)
        counts[choice["possibility_id"]]+=1
    return selected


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
