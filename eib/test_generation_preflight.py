import copy
import unittest
from eib.generation_preflight import build
from eib.test_planner import REG,R,P,C
T={"target_id":"t1","reference_id":"r1","subtopic_code":P["subtopic_code"],
   "concept_id":"c1","qp_id":"q1","archetype_id":"a1","possibility_id":"poss1","difficulty":"S2",
   "catalog_synced_at":"v1","source_sha":"s1","reviewer_id":"test-review",
   "review_evidence":"synthetic","mapping_review":"approved_exact_reasoning_target","originality_review_plan":"required"}
CAT=copy.deepcopy(C);CAT.update(master_active=True,synced_at="v1",source_sha="s1")
q=CAT["catalog"]["concepts"][0]["patterns"][0];q["archetypes"]=[{"id":"a1"}]
q["possibilities"][0]["question_codes"]=[]
PROG={"subtopic_code":P["subtopic_code"],"possibility_id":"poss1","difficulty":"S2",
      "catalog_synced_at":"v1","source_sha":"s1","saved_count":0,"legacy_match_count":0,
      "pending_review_count":0,"coverage_status":"eligible"}
class Tests(unittest.TestCase):
    def run_case(self,t=None,r=None,c=None,p=None):
        return build(REG,[R if r is None else r],[T if t is None else t],
                     [CAT if c is None else c],[PROG if p is None else p])
    def state(self,**kw):return self.run_case(**kw)["targets"][0]["state"]
    def test_ready_but_never_authorized(self):
        x=self.run_case();self.assertEqual(x["targets"][0]["state"],"ready_for_isolated_execution_review")
        self.assertFalse(x["dispatch_authorized"]);self.assertFalse(x["targets"][0]["generation_authorized"])
        self.assertEqual(x["targets"][0]["qf_target_scope"]["count"],1)
    def test_permission(self):self.assertEqual(self.state(r={**R,"permission_status":"pending_review"}),"blocked_reference")
    def test_stale(self):self.assertEqual(self.state(t={**T,"source_sha":"old"}),"blocked_stale_review")
    def test_mapping(self):self.assertEqual(self.state(t={**T,"mapping_review":"pending"}),"blocked_mapping_review")
    def test_covered(self):self.assertEqual(self.state(p={**PROG,"legacy_match_count":1}),"already_covered_review_reuse")
    def test_review(self):self.assertEqual(self.state(p={**PROG,"pending_review_count":1}),"blocked_pending_review")
    def test_progress_stale(self):self.assertEqual(self.state(p={**PROG,"catalog_synced_at":"old"}),"blocked_progress_missing_or_stale")
    def test_wrong_archetype(self):self.assertEqual(self.state(t={**T,"archetype_id":"wrong"}),"blocked_path_eligibility")
    def test_master_inactive(self):self.assertEqual(self.state(c={**CAT,"master_active":False}),"blocked_catalog")
    def test_unexpected_status(self):self.assertEqual(self.state(p={**PROG,"coverage_status":"unknown"}),"blocked_progress_missing_or_stale")
    def test_duplicate_target(self):
        x=build(REG,[R],[T,{**T,"target_id":"t2"}],[CAT],[PROG])
        self.assertEqual(x["targets"][1]["state"],"duplicate_target")
    def test_unknown_id(self):self.assertEqual(self.state(t={**T,"possibility_id":"unknown"}),"blocked_ambiguous_or_missing_path")
if __name__=="__main__":unittest.main()
