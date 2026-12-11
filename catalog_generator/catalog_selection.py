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

def numeric_only_sibling(target, choices, covered):
    """Conservatively flag a numeric-only duplicate of an already-covered QP sibling.

    This is NOT academic saturation and does not mutate a catalog. Only identical
    givens STRUCTURE and unknown within the same QP/difficulty are blocked.
    New unknowns, different givens structures and independent reasoning tasks
    remain eligible. Ambiguous cases are left for downstream academic checks.
    """
    def skeleton(value):
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, sort_keys=True)
        text = str(value or "").casefold()
        # Strip only literal numeric quantities, leaving all variable names,
        # algebraic operators and textual qualifiers intact.
        text = re.sub(r"(?<![a-z])[-+]?\d+(?:[.,]\d+)?(?:e[-+]?\d+)?", "#", text)
        return re.sub(r"\s+", " ", text).strip()

    if not target.get("qp_id") or not target.get("unknown") or not target.get("givens"):
        return False
    target_givens = skeleton(target["givens"])
    target_unknown = skeleton(target["unknown"])
    target_steps = skeleton(target.get("reasoning_steps"))
    for peer in choices:
        if (peer.get("possibility_id") == target.get("possibility_id")
                or peer.get("qp_id") != target.get("qp_id")
                or peer.get("difficulty") != target.get("difficulty")
                or not covered.get(peer.get("possibility_id"), 0)):
            continue
        if not (peer.get("unknown") and peer.get("givens")):
            continue
        if (skeleton(peer["unknown"]) != target_unknown
                or skeleton(peer["givens"]) != target_givens):
            continue
        peer_steps = skeleton(peer.get("reasoning_steps"))
        # Distinct described inference is left for academic review, not
        # deterministically blocked as a numeric clone.
        if target_steps and peer_steps and target_steps != peer_steps:
            continue
        # Also catch duplicated catalog records with identical givens:
        # the previous condition required their raw text to differ.
        # This flags a review candidate; it never deletes its source.
        return True
    return False


def prompt_suffix(guidance):
    return "\nSAVED CATALOG GUIDANCE (do not regenerate catalog):\n" + json.dumps(guidance, ensure_ascii=False)

def _rest_rows(table, subtopic_code, *, url=None, key=None, fields="*"):
    url=(url or os.environ.get("SUPABASE_URL","")).rstrip("/")
    key=key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY","")
    if not url.startswith("https://") or not key:
        raise RuntimeError("Saved catalog coverage cannot be checked")
    for page in range(100):
        query=urllib.parse.urlencode({"select":fields,"subtopic_code":"eq."+str(subtopic_code),
                                    "limit":"1000","offset":str(page*1000)})
        request=urllib.request.Request(url+"/rest/v1/"+table+"?"+query,
                       headers={"apikey":key,"Authorization":"Bearer "+key})
        with urllib.request.urlopen(request,timeout=30) as response:
            rows=json.load(response)
        if not isinstance(rows,list):
            raise RuntimeError("Invalid CIRE coverage response")
        yield from rows
        if len(rows)<1000:
            return
    raise RuntimeError("Catalog coverage exceeds 100000 records")


def load_possibility_progress(subtopic_code, *, url=None, key=None):
    """Read authoritative per-possibility coverage and rejection status."""
    return {row["possibility_id"]:row for row in _rest_rows(
        "question_cire_possibility_progress",subtopic_code,url=url,key=key,
        fields="possibility_id,difficulty,saved_count,legacy_match_count,rejected_count,pending_review_count,coverage_status")}


def assert_legacy_reconciled(subtopic_code, *, url=None, key=None):
    """Fail closed if legacy questions have not yet received reasoning checks."""
    url=(url or os.environ.get("SUPABASE_URL","")).rstrip("/")
    key=key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY","")
    q=urllib.parse.urlencode({"select":"id","code":"eq."+str(subtopic_code),"limit":"1"})
    req=urllib.request.Request(url+"/rest/v1/subtopics?"+q,headers={"apikey":key,"Authorization":"Bearer "+key})
    with urllib.request.urlopen(req,timeout=30) as resp:
        st=json.load(resp)
    if len(st)!=1: raise RuntimeError("Master subtopic missing")
    qids=set()
    for page in range(100):
        q=urllib.parse.urlencode({"select":"id","subtopic_id":"eq."+st[0]["id"],"limit":1000,"offset":page*1000})
        req=urllib.request.Request(url+"/rest/v1/questions?"+q,headers={"apikey":key,"Authorization":"Bearer "+key})
        with urllib.request.urlopen(req,timeout=30) as resp: rows=json.load(resp)
        qids.update(r["id"] for r in rows)
        if len(rows)<1000:break
    mapped={r["question_id"] for r in _rest_rows("question_catalog_provenance",subtopic_code,url=url,key=key,fields="question_id")}
    catalog={r["synced_at"] for r in _rest_rows("question_cire_catalog",subtopic_code,url=url,key=key,fields="synced_at")}
    if len(catalog)!=1:raise RuntimeError("Saved CIRE catalog not found")
    reconciled={r["question_id"] for r in _rest_rows("question_cire_reconciliation",subtopic_code,url=url,key=key,fields="question_id,catalog_synced_at")
                if r.get("catalog_synced_at") in catalog}
    missing=qids-mapped-reconciled
    if missing:
        raise RuntimeError(f"{len(missing)} existing questions require CIRE reasoning reconciliation before further generation")


def load_saved_catalog_coverage(subtopic_code, *, url=None, key=None):
    """Coverage includes previously saved CIRE provenance and reviewed legacy matches."""
    progress=load_possibility_progress(subtopic_code,url=url,key=key)
    return Counter({pid:int(row.get("saved_count",0))+int(row.get("legacy_match_count",0))
                    for pid,row in progress.items()})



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
    question_total=sum(saved_counts.get(p["possibility_id"],0) for p in eligible)
    return {"status":status,"difficulty":guidance["difficulty"],
        "possibilities":total,"covered":used,"uncovered":total-used,
        "saved_question_count":question_total,
        "practice_depth":{"saved_questions":question_total,
                          "covered_paths":used,
                          "additional_questions":max(0,question_total-used),
                          "capacity":"unassessed"},
        "note":"Coverage is not proof of saturation; practice capacity requires independent evidence."}


def select_targets(guidance, count, saved_counts=None, *, generation_mode="coverage"):
    """Select uncovered reasoning paths or covered paths for distinct practice.

    Coverage is the backward-compatible default. Practice does not imply
    saturation and still runs the full correctness/uniqueness validators.
    """
    if generation_mode not in ("coverage","practice"):
        raise ValueError("Generation mode must be coverage or practice")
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
    # Skip reasoning paths already flagged for academic review in automatic runs.
    if os.environ.get("CATALOG_AUTO_SKIP_REVIEW", "").lower() in {"true","1","yes"}:
        progress=load_possibility_progress(guidance["subtopic_code"])
        choices=[p for p in choices if progress.get(p["possibility_id"],{}).get("coverage_status") != "review_required"]
    # Pending reviews block only their own possibility, not a whole QP.
    # Same-QP siblings remain limited to one per generation batch below.
    if os.environ.get("CATALOG_PREFLIGHT_SKIP_PENDING", "true").lower() in {"true","1","yes"}:
        progress=load_possibility_progress(guidance["subtopic_code"])
        choices=[p for p in choices
                 if not int(progress.get(p["possibility_id"],{}).get("pending_review_count") or 0)
                 and progress.get(p["possibility_id"],{}).get("coverage_status") != "review_required"]
    if os.environ.get("CATALOG_AUTO_EXCLUDE_IDS"):
        excluded=set(json.loads(os.environ["CATALOG_AUTO_EXCLUDE_IDS"]))
        choices=[p for p in choices if p["possibility_id"] not in excluded]
    if generation_mode=="coverage" and assess_saturation(guidance,counts)["status"]=="saturated":
        raise ValueError("Subtopic difficulty explicitly marked SATURATED with evidence")
    # Coverage discovers missing paths; practice deepens already represented paths.
    # Neither mode manufactures a numeric quota or declares saturation.
    if generation_mode=="coverage":
        candidates=[p for p in choices if counts.get(p["possibility_id"],0)==0
                    and not numeric_only_sibling(p, guidance["possibilities"], counts)]
    else:
        candidates=sorted(
            (p for p in choices if counts.get(p["possibility_id"],0)>0),
            key=lambda p:(counts[p["possibility_id"]],p["possibility_id"]))
    selected=[]
    selected_qps=set()
    for p in candidates:
        if p["qp_id"] in selected_qps:
            continue
        selected.append(p)
        selected_qps.add(p["qp_id"])
        if len(selected)>=count:
            break
    if not selected:
        if generation_mode=="practice":
            raise ValueError("No covered eligible CIRE possibilities for practice depth; complete initial coverage or review pending candidates")
        raise ValueError("No eligible uncovered CIRE possibilities at this difficulty; review saved coverage, pending reviews and catalog quality")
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
