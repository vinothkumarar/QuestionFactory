import copy
import unittest
from unittest.mock import patch
from eib.qf_handoff import preview_handoff,FLAGS
from catalog_generator import catalog_selection as qf

CODE="P1_CH1_ST1"
P={"id":"path1","difficulty":"S2","status":"generated","givens":"Given length 4 and width 3","unknown":"Area", "reasoning_steps":["Multiply the dimensions."]}
PROG={**P,"saved_count":0,"legacy_match_count":0,"pending_review_count":0,"coverage_status":"uncovered"}
S={"code":CODE,"reference_id":"fixture","source_registered":True,"source_cleared":True,"student_delivery":False,
   "checked_at":"2026-12-31T10:30:00Z","revision":"fixture-rev","catalog_status":"active","is_master_active":True,
   "possibility_count":1,"paths":[PROG],"native_question_count":0,"native_draft_count":0,"native_verified_active_count":0,
   "native_unreconciled_count":0,"native_reuse_candidates":[],"queue_items":[],"chapter_queues":[],"sessions":[],
   "jobs":[],"quality_jobs":[],"missing_candidates":[],
   "raw_catalog":{"_cire_review":{"status":"active"},"concepts":[{"id":"c1","name":"fixture","patterns":[{"id":"qp1",
      "archetypes":[{"id":"a1","name":"fixture"}],"possibilities":[P]}]}]}}
R={"draft_id":"draft1","reference_id":"fixture","subtopic_code":CODE,"difficulty":"S2",
   "checked_at":S["checked_at"],"catalog_revision":S["revision"],"route":"uncovered_existing_path","answer_validated":True,
   "exact_matches":[{"id":"path1","difficulty":"S2","covered":False,"pending_review":False}],**FLAGS}
def run(s=None,r=None):
    result=preview_handoff({**FLAGS,"mode":"read_only_coverage_gap_review","generation_calls":0,"database_writes":0,
                            "rows":[copy.deepcopy(r or R)]},[copy.deepcopy(s or S)])
    assert all(result[k] is False for k in FLAGS)
    assert result["generation_calls"]==result["database_writes"]==0
    return result["rows"][0]
class HandoffTests(unittest.TestCase):
    def test_real_native_selector_scoped_exact_target(self):
        with patch.object(qf,"select_targets",wraps=qf.select_targets) as select:
            r=run()
        self.assertEqual(r["state"],"native_selector_verified_preview")
        self.assertEqual(r["qf_scope"]["possibility_ids"],["path1"])
        self.assertEqual(r["qf_scope"]["count"],1)
        select.assert_called_once()
    def test_source_pending_blocks_before_native(self):
        with patch.object(qf,"select_targets",side_effect=AssertionError("must not select")):
            r=run({**S,"source_cleared":False})
        self.assertIn("source_clearance_required",r["blockers"])
    def test_unreconciled_native_questions_block_generation(self):
        self.assertIn("legacy_reasoning_reconciliation_required",run({**S,"native_unreconciled_count":270})["blockers"])
    def test_existing_queue_stops_selection(self):
        self.assertIn("existing_work_or_review",run({**S,"chapter_queues":[{"status":"running"}]})["blockers"])
    def test_non_exact_does_not_select(self):
        self.assertIn("semantic_gap_review",run(r={**R,"route":"semantic_gap_review"})["blockers"])
    def test_revision_mismatch(self):
        self.assertEqual(run(r={**R,"catalog_revision":"wrong"})["state"],"blocked_snapshot")
    def test_raw_catalog_drift(self):
        s=copy.deepcopy(S);s["raw_catalog"]["concepts"][0]["patterns"][0]["possibilities"][0]["unknown"]="changed"
        self.assertEqual(run(s)["state"],"blocked_catalog_snapshot_mismatch")
    def test_incomplete_progress(self):
        s=copy.deepcopy(S);s["paths"][0]["saved_count"]=None
        self.assertEqual(run(s)["state"],"blocked_incomplete_native_progress")
    def test_native_pending(self):
        s=copy.deepcopy(S);s["paths"][0]["pending_review_count"]=1
        self.assertEqual(run(s)["state"],"blocked_pending_review")
    def test_native_numeric_sibling_filter(self):
        s=copy.deepcopy(S);p={**P,"id":"path2","givens":"Given length 5 and width 5"}
        s["raw_catalog"]["concepts"][0]["patterns"][0]["possibilities"].append(p)
        s["paths"].append({**p,"saved_count":1,"legacy_match_count":0,"pending_review_count":0,"coverage_status":"covered"})
        s["possibility_count"]=2
        self.assertEqual(run(s)["state"],"blocked_native_selector_or_snapshot")
    def test_covered_no_new_generation(self):
        s=copy.deepcopy(S);s["paths"][0].update(saved_count=1,coverage_status="covered")
        self.assertEqual(run(s)["state"],"blocked_coverage_changed")
        r={**R,"route":"reuse_existing_coverage"}
        self.assertEqual(run(s,r)["state"],"blocked_no_verified_reuse_candidate")
        s["native_reuse_candidates"]=[{"question_id":"q1","possibility_id":"path1","concept_id":"c1","qp_id":"qp1",
                   "archetype_id":"a1","status":"active","is_verified":True,"semantic_verdict":"pass"}]
        with patch.object(qf,"select_targets",side_effect=AssertionError("reuse cannot select generation")):
            candidate=run(s,r)
        self.assertEqual(candidate["state"],"reuse_review_preview")
        self.assertEqual(candidate["reuse_candidate_ids"],["q1"])
        s["native_reuse_candidates"][0]["is_verified"]=False
        self.assertEqual(run(s,r)["state"],"blocked_no_verified_reuse_candidate")
    def test_student_gate_must_be_off(self):
        self.assertEqual(run({**S,"student_delivery":True})["state"],"blocked_snapshot")
if __name__=="__main__":unittest.main()
