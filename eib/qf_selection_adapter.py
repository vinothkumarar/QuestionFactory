"""Offline bridge to the actual existing QF selector; no model or persistence.

Single-process, offline review tool only. All QF reads are replaced with a supplied
consistent private snapshot; do not call from concurrent web requests.
"""
import json
from unittest.mock import patch
from eib.generation_preflight import build

def select_from_snapshot(registry,references,targets,catalogs,progress):
    from catalog_generator import catalog_selection as qf
    preflight=build(registry,references,targets,catalogs,progress)
    rows={c["subtopic_code"]:c for c in catalogs}
    for intent in preflight["targets"]:
        if intent["state"]!="ready_for_isolated_execution_review":
            continue
        code=intent["subtopic_code"];pid=intent["possibility_id"]
        row=rows[code];difficulty=intent["qf_target_scope"]["difficulty"]
        available={p["possibility_id"]:p for p in progress if p["subtopic_code"]==code}
        # Use the existing QF guidance builder, but disallow its network reader.
        with patch.object(qf,"load_active_catalog",return_value=row):
            guidance=qf.build_catalog_guidance(code,difficulty)
        ids={p["possibility_id"] for p in guidance["possibilities"] if p.get("possibility_id")}
        if any(i not in available or available[i].get("catalog_synced_at")!=row.get("synced_at")
               or available[i].get("source_sha")!=row.get("source_sha")
               or any(type(available[i].get(k)) is not int or available[i][k]<0
                      for k in ("saved_count","legacy_match_count","pending_review_count"))
               for i in ids):
            intent["state"]="blocked_incomplete_qf_progress_snapshot";continue
        counts={i:available[i]["saved_count"]+available[i]["legacy_match_count"] for i in ids}
        # Explicitly preserve QF's pending/review filters and complete sibling
        # context; the include list limits selection to the one reviewed target.
        flags={"CATALOG_AUTO_INCLUDE_IDS":json.dumps([pid]),"CATALOG_AUTO_EXCLUDE_IDS":"[]",
               "CATALOG_AUTO_SKIP_REVIEW":"true","CATALOG_PREFLIGHT_SKIP_PENDING":"true"}
        try:
            with patch.dict("os.environ",flags),patch.object(qf,"load_possibility_progress",return_value=available):
                selected=qf.select_targets(guidance,1,counts,generation_mode="coverage")
        except ValueError:
            intent["state"]="blocked_qf_selector";continue
        if [s.get("possibility_id") for s in selected]!=[pid]:
            intent["state"]="blocked_qf_target_mismatch";continue
        intent["state"]="qf_selection_verified_offline"
    return preflight
