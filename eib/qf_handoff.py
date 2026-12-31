"""Private Phase 17 preview. Use the existing QF selector, never dispatch.

Run only in a single private operator process against a fresh, trusted management
snapshot. The Phase 16 report is recomputed from the original drafts by the CLI;
no browser flags or supplied review statements authorize production operations.
"""
import argparse
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch
from catalog_generator import catalog_selection as qf

FLAGS={"dispatch_authorized":False,"generation_authorized":False,
       "publication_authorized":False,"student_visible":False}
ROUTES={"reuse_existing_coverage","uncovered_existing_path"}

def integer(value):
    return type(value) is int and value>=0

def valid_progress(p):
    return (all(integer(p.get(k)) for k in ("saved_count","legacy_match_count","pending_review_count"))
            and p.get("coverage_status") in ("eligible","uncovered","covered","review_required"))

def blocked_network(*args,**kwargs):
    raise RuntimeError("Network disabled in EIB selector preview")

def preview_handoff(report,snapshots):
    if (report.get("mode")!="read_only_coverage_gap_review" or
        any(report.get(k) is not False for k in FLAGS) or
        report.get("generation_calls")!=0 or report.get("database_writes")!=0 or
        not isinstance(report.get("rows"),list) or not 1<=len(report["rows"])<=20):
        raise ValueError("Phase 16 private preview required")
    by_key={}
    for s in snapshots:
        key=(s["code"],s["reference_id"])
        if key in by_key: raise ValueError("Ambiguous management snapshot")
        by_key[key]=s
    results=[]
    for r in report["rows"]:
        item={**FLAGS,"draft_id":r["draft_id"],"subtopic_code":r["subtopic_code"],
              "reference_id":r["reference_id"],"difficulty":r["difficulty"],
              "coverage_route":r["route"],"state":"blocked_snapshot",
              "independent_academic_and_originality_review_required":True}
        results.append(item)
        s=by_key.get((r["subtopic_code"],r["reference_id"]))
        if (not s or r.get("checked_at")!=s.get("checked_at") or not s.get("checked_at")
                or r.get("catalog_revision")!=s.get("revision") or s.get("student_delivery") is not False
                or s.get("is_master_active") is not True or
                not all(integer(s.get(k)) for k in ("native_question_count","native_draft_count",
                    "native_verified_active_count","native_unreconciled_count")) or
                not isinstance(s.get("native_reuse_candidates"),list)):
            continue
        item.update({k:s[k] for k in ("native_question_count","native_draft_count",
                    "native_verified_active_count","native_unreconciled_count")})
        item["catalog_revision"]=s["revision"]
        blockers=[]
        if s.get("source_registered") is not True or s.get("source_cleared") is not True:
            blockers.append("source_clearance_required")
        if r["route"] not in ROUTES: blockers.append(r["route"])
        if r.get("answer_validated") is not True: blockers.append("answer_review_required")
        if r["route"]=="uncovered_existing_path" and s["native_unreconciled_count"]:
            blockers.append("legacy_reasoning_reconciliation_required")
        if any(not isinstance(s.get(k),list) or s[k] for k in
               ("queue_items","chapter_queues","sessions","jobs","quality_jobs","missing_candidates")):
            blockers.append("existing_work_or_review")
        if blockers:
            item["state"]="blocked_source_or_coverage"
            item["blockers"]=list(dict.fromkeys(blockers));continue
        matches=r.get("exact_matches")
        if not isinstance(matches,list) or len(matches)!=1 or matches[0].get("difficulty")!=r["difficulty"]:
            item["state"]="blocked_exact_target";continue
        pid=matches[0].get("id")
        catalog=s.get("raw_catalog")
        if (not isinstance(catalog,dict) or catalog.get("_cire_review",{}).get("status")!="active"
                or not s.get("revision") or s.get("catalog_status")!="active"):
            item["state"]="blocked_catalog";continue
        try:
            raw_paths=[p for c in catalog["concepts"] for qp in c["patterns"] for p in qp["possibilities"]]
            raw_map={p["id"]:p for p in raw_paths}
            progress={p["id"]:p for p in s["paths"]}
            fields=("difficulty","givens","unknown","reasoning_steps","status")
            if (len(raw_map)!=len(raw_paths) or len(progress)!=len(s["paths"]) or raw_map.keys()!=progress.keys()
                    or len(raw_map)!=s.get("possibility_count") or
                    any(any(p.get(k)!=progress[i].get(k) for k in fields) for i,p in raw_map.items())):
                item["state"]="blocked_catalog_snapshot_mismatch";continue
            with patch.object(qf,"load_active_catalog",return_value={"subtopic_code":s["code"],"catalog":catalog}), \
                 patch.object(qf,"open_read_with_retry",side_effect=blocked_network), \
                 patch("urllib.request.urlopen",side_effect=blocked_network):
                guidance=qf.build_catalog_guidance(s["code"],r["difficulty"])
            choices=guidance["possibilities"]
            matched=[p for p in choices if p.get("possibility_id")==pid and p.get("difficulty")==r["difficulty"]
                     and len(p.get("archetype_ids",[]))==1 and p.get("concept_id") and p.get("qp_id") and p["archetype_ids"][0]]
            if len(matched)!=1:
                item["state"]="blocked_native_path_ineligible";continue
            target=matched[0]
            if any(not valid_progress(progress.get(p.get("possibility_id"),{})) for p in choices):
                item["state"]="blocked_incomplete_native_progress";continue
            p=progress[pid]
            if p["pending_review_count"] or p["coverage_status"]=="review_required":
                item["state"]="blocked_pending_review";continue
            item["possibility_id"]=pid
            item["native_path"]={"concept_id":target["concept_id"],"qp_id":target["qp_id"],"archetype_id":target["archetype_ids"][0]}
            count=p["saved_count"]+p["legacy_match_count"]
            covered=bool(count or p["coverage_status"]=="covered" or target.get("existing_question_codes"))
            if r["route"]=="reuse_existing_coverage":
                if not covered:
                    item["state"]="blocked_coverage_changed";continue
                candidates=[q["question_id"] for q in s["native_reuse_candidates"]
                            if q.get("possibility_id")==pid and q.get("concept_id")==target["concept_id"]
                            and q.get("qp_id")==target["qp_id"] and q.get("archetype_id")==target["archetype_ids"][0]
                            and str(q.get("status","")).lower()=="active" and q.get("is_verified") is True
                            and q.get("semantic_verdict")=="pass" and isinstance(q.get("question_id"),str)]
                item["reuse_candidate_ids"]=sorted(set(candidates))
                item["state"]="reuse_review_preview" if candidates else "blocked_no_verified_reuse_candidate"
                continue
            if covered:
                item["state"]="blocked_coverage_changed";continue
            if p["coverage_status"] not in ("eligible","uncovered"):
                item["state"]="blocked_native_path_ineligible";continue
            counts={k:v["saved_count"]+v["legacy_match_count"] for k,v in progress.items() if valid_progress(v)}
            flags={"CATALOG_AUTO_INCLUDE_IDS":json.dumps([pid]),"CATALOG_AUTO_EXCLUDE_IDS":"[]",
                   "CATALOG_AUTO_SKIP_REVIEW":"true","CATALOG_PREFLIGHT_SKIP_PENDING":"true"}
            with patch.dict(os.environ,flags),patch.object(qf,"load_possibility_progress",return_value=progress), \
                 patch.object(qf,"open_read_with_retry",side_effect=blocked_network), \
                 patch("urllib.request.urlopen",side_effect=blocked_network):
                selected=qf.select_targets(guidance,1,counts,generation_mode="coverage")
            if [p["possibility_id"] for p in selected]!=[pid]:
                item["state"]="blocked_native_selector_mismatch";continue
            item["state"]="native_selector_verified_preview"
            item["qf_scope"]={"subtopic_code":s["code"],"difficulty":r["difficulty"],
                              "possibility_ids":[pid],"count":1,"generation_mode":"coverage"}
        except (KeyError,TypeError,ValueError,RuntimeError,LookupError,AttributeError):
            item["state"]="blocked_native_selector_or_snapshot"
    counts={}
    for r in results:counts[r["state"]]=counts.get(r["state"],0)+1
    return {**FLAGS,"mode":"private_qf_handoff_preview","recheck_required":True,
            "generation_calls":0,"database_writes":0,"rows":results,"state_counts":counts}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("drafts",type=Path);ap.add_argument("snapshot",type=Path)
    args=ap.parse_args()
    root=Path(__file__).resolve().parents[1]
    report=json.loads(subprocess.check_output(["node",str(root/"eib/backend/coverage-gap-cli.mjs"),
                                              "report",str(args.drafts.resolve()),str(args.snapshot.resolve())],
                                             cwd=root,text=True,timeout=30))
    print(json.dumps(preview_handoff(report,json.loads(args.snapshot.read_text())),indent=2))

if __name__=="__main__": main()
