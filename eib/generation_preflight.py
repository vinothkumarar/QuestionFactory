"""Prepare target-scoped EIB review intents; never dispatch or publish.

Reuse the QF catalog/progress schema. Inputs must be private verified exports,
not browser declarations. No API, subprocess, database write or model call.
"""
import argparse
import json
from pathlib import Path
from eib.planner import CODE, LEVELS, INELIGIBLE, add_unique, reference_allowed

def nonempty(value):
    return isinstance(value,str) and bool(value.strip())

def count_valid(row,key):
    return type(row.get(key)) is int and row[key]>=0

def build(registry,references,targets,catalogs,progress):
    if registry.get("schema_version")!=1:
        raise ValueError("Unsupported registry")
    sources=add_unique(registry["sources"],"id")
    refs=add_unique(references,"reference_id")
    cats=add_unique(catalogs,"subtopic_code")
    add_unique(targets,"target_id")
    states={}
    for p in progress:
        k=(p.get("subtopic_code"),p.get("possibility_id"))
        if not all(nonempty(i) for i in k) or k in states:
            raise ValueError("Missing or duplicate progress key")
        states[k]=p
    used=set();out=[]
    for t in targets:
        code=t.get("subtopic_code");pid=t.get("possibility_id")
        result={"target_id":t["target_id"],"subtopic_code":code,"possibility_id":pid,
                "state":"blocked_invalid_target","generation_authorized":False,
                "publishable":False}
        out.append(result)
        if (not nonempty(code) or not CODE.fullmatch(code) or t.get("difficulty") not in LEVELS
                or not all(nonempty(t.get(k)) for k in ("reference_id","concept_id","qp_id","archetype_id","possibility_id",
                                                         "catalog_synced_at","source_sha","reviewer_id","review_evidence"))):
            continue
        if not reference_allowed(refs.get(t["reference_id"],{}),sources):
            result["state"]="blocked_reference";continue
        if t.get("mapping_review")!="approved_exact_reasoning_target" or t.get("originality_review_plan")!="required":
            result["state"]="blocked_mapping_review";continue
        row=cats.get(code,{})
        cat=row.get("catalog") or {}
        if row.get("master_active") is not True or cat.get("_cire_review",{}).get("status")!="active":
            result["state"]="blocked_catalog";continue
        if row.get("synced_at")!=t["catalog_synced_at"] or row.get("source_sha")!=t["source_sha"]:
            result["state"]="blocked_stale_review";continue
        matches=[]
        for c in cat.get("concepts",[]):
            for q in c.get("patterns",[]):
                for p in q.get("possibilities",[]):
                    if p.get("id")==pid:
                        matches.append((c,q,p))
        if len(matches)!=1:
            result["state"]="blocked_ambiguous_or_missing_path";continue
        c,q,p=matches[0];archetypes=q.get("archetypes") or []
        if (c.get("id")!=t["concept_id"] or q.get("id")!=t["qp_id"] or len(archetypes)!=1
                or archetypes[0].get("id")!=t["archetype_id"] or p.get("difficulty")!=t["difficulty"]
                or str(p.get("status","")).casefold() in INELIGIBLE):
            result["state"]="blocked_path_eligibility";continue
        pr=states.get((code,pid),{})
        if (not all(count_valid(pr,k) for k in ("saved_count","legacy_match_count","pending_review_count"))
                or pr.get("catalog_synced_at")!=row.get("synced_at") or pr.get("source_sha")!=row.get("source_sha")
                or pr.get("difficulty")!=t["difficulty"] or pr.get("coverage_status") not in ("eligible","uncovered","covered","review_required")):
            result["state"]="blocked_progress_missing_or_stale";continue
        if pr["pending_review_count"] or pr.get("coverage_status")=="review_required":
            result["state"]="blocked_pending_review";continue
        if pr["saved_count"] or pr["legacy_match_count"] or pr["coverage_status"]=="covered" or p.get("question_codes"):
            result["state"]="already_covered_review_reuse";continue
        if (code,pid) in used:
            result["state"]="duplicate_target";continue
        used.add((code,pid))
        result["state"]="ready_for_isolated_execution_review"
        result["qf_target_scope"]={"subtopic_code":code,"difficulty":t["difficulty"],"count":1,
                                  "possibility_ids":[pid],"generation_mode":"coverage"}
        result["note"]="Intent only. Existing dispatch workflow does not safely isolate EIB persistence or costs."
    return {"schema_version":1,"mode":"offline_intent_only","generation_calls":0,"database_writes":0,
            "dispatch_authorized":False,"targets":out}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--registry",type=Path,default=Path(__file__).with_name("registry.json"))
    ap.add_argument("--input",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args()
    if a.output.resolve() in (a.input.resolve(),a.registry.resolve()):
        ap.error("Output must not overwrite inputs")
    payload=json.loads(a.input.read_text())
    out=build(json.loads(a.registry.read_text()),payload["references"],payload["targets"],
              payload["catalogs"],payload["progress"])
    with a.output.open("x",encoding="utf-8") as f: json.dump(out,f,indent=2);f.write("\n")
if __name__=="__main__":main()
