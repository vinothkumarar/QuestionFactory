import copy
import json
import unittest
from pathlib import Path
from eib.planner import plan

REG = json.loads(Path(__file__).with_name("registry.json").read_text())
# Synthetic fixtures only: no real paper or source approval is represented.
R = {"reference_id":"r1","source_id":"jee-main-nta","exam":"JEE Main","year":2026,
     "document_url":"https://example.invalid/synthetic","document_id":"demo",
     "locator":"synthetic test","reviewer_id":"test-only","permission_evidence":"synthetic test only",
     "verification_status":"verified","permission_status":"approved_for_internal_pattern_analysis"}
P = {"pattern_id":"p1","reference_id":"r1","subtopic_code":"P1_CH1_ST1","concept_id":"c1","qp_id":"q1",
     "givens":"initial energy and loss fraction","unknown":"remaining energy","reasoning_steps":"multiply by retained fraction","difficulty":"S2"}
M = {"id":"poss1", **{k:P[k] for k in ("givens","unknown","reasoning_steps","difficulty")}, "status":"generated","question_codes":["DEMO"]}
C = {"subtopic_code":P["subtopic_code"],"catalog":{"_cire_review":{"status":"active"},
     "concepts":[{"id":"c1","patterns":[{"id":"q1","possibilities":[M]}]}]}}

class TestPlanner(unittest.TestCase):
    def run_case(self, pat=None, ref=None, cat=None):
        return plan(REG,[copy.deepcopy(R if ref is None else ref)],
                    [copy.deepcopy(P if pat is None else pat)],
                    [] if cat == [] else [copy.deepcopy(C if cat is None else cat)])
    def status(self, **kw):
        return self.run_case(**kw)["patterns"][0]["status"]
    def test_covered(self): self.assertEqual(self.status(),"existing_match_has_question_codes")
    def test_no_codes(self):
        c=copy.deepcopy(C); c["catalog"]["concepts"][0]["patterns"][0]["possibilities"][0]["question_codes"]=[]
        self.assertEqual(self.status(cat=c),"existing_match_no_question_codes")
    def test_gap(self):
        self.assertEqual(self.status(pat={**P,"unknown":"initial energy"}),"review_potential_gap")
    def test_unknown_qp(self): self.assertEqual(self.status(pat={**P,"qp_id":"q9"}),"review_new_concept_or_qp")
    def test_pending_permission(self): self.assertEqual(self.status(ref={**R,"permission_status":"pending_review"}),"blocked_reference")
    def test_no_evidence(self): self.assertEqual(self.status(ref={**R,"permission_evidence":""}),"blocked_reference")
    def test_wrong_exam(self): self.assertEqual(self.status(ref={**R,"exam":"NEET UG"}),"blocked_reference")
    def test_bad_url(self): self.assertEqual(self.status(ref={**R,"document_url":"file:///private"}),"blocked_reference")
    def test_no_catalog(self): self.assertEqual(self.status(cat=[]),"blocked_missing_catalog")
    def test_inactive(self):
        c=copy.deepcopy(C); c["catalog"]["_cire_review"]["status"]="inactive"
        self.assertEqual(self.status(cat=c),"blocked_catalog_review")
    def test_raw_question_field(self): self.assertEqual(self.status(pat={**P,"question":"original wording"}),"blocked_invalid_pattern")
    def test_difficulty_conflict(self): self.assertEqual(self.status(pat={**P,"difficulty":"S3"}),"review_existing_match")
    def test_ineligible(self):
        c=copy.deepcopy(C); c["catalog"]["concepts"][0]["patterns"][0]["possibilities"][0]["status"]="quarantined"
        self.assertEqual(self.status(cat=c),"review_existing_match")
    def test_duplicate(self):
        p2={**P,"pattern_id":"p2"}
        r=plan(REG,[R],[P,p2],[C])
        self.assertEqual(r["patterns"][1]["status"],"duplicate_pattern_review")
    def test_idempotent_no_write(self):
        before=copy.deepcopy(C)
        r=self.run_case()
        self.assertEqual(r,self.run_case())
        self.assertEqual(C,before)
        self.assertFalse(r["patterns"][0]["generation_authorized"])
        self.assertEqual((r["generation_calls"],r["database_writes"]),(0,0))
    def test_operator_retained(self):
        self.assertEqual(self.status(pat={**P,"givens":"initial energy + loss fraction"}),"review_potential_gap")
    def test_live_steps_array(self):
        c=copy.deepcopy(C); c["catalog"]["concepts"][0]["patterns"][0]["possibilities"][0]["reasoning_steps"]=[P["reasoning_steps"]]
        self.assertEqual(self.status(cat=c),"existing_match_has_question_codes")
    def test_multistep_order(self):
        c=copy.deepcopy(C); c["catalog"]["concepts"][0]["patterns"][0]["possibilities"][0]["reasoning_steps"]=["first","second"]
        self.assertEqual(self.status(cat=c,pat={**P,"reasoning_steps":["first","second"]}),"existing_match_has_question_codes")
        self.assertEqual(self.status(cat=c,pat={**P,"reasoning_steps":["second","first"]}),"review_potential_gap")
    def test_malformed_catalog_signature_is_not_gap(self):
        c=copy.deepcopy(C); c["catalog"]["concepts"][0]["patterns"][0]["possibilities"][0]["reasoning_steps"]=None
        self.assertEqual(self.status(cat=c),"review_catalog_signature_structure")
    def test_invalid_steps(self):
        self.assertEqual(self.status(pat={**P,"reasoning_steps":[]}),"blocked_invalid_pattern")
    def test_duplicate_reference_id(self):
        with self.assertRaises(ValueError): plan(REG,[R,R],[P],[C])
if __name__ == "__main__": unittest.main()
