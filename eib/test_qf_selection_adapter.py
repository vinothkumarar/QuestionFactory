import copy
import unittest
from eib.test_generation_preflight import REG,R,T,CAT,PROG
from eib.qf_selection_adapter import select_from_snapshot
class Tests(unittest.TestCase):
    def test_real_selector_exact_target(self):
        r=select_from_snapshot(REG,[R],[T],[CAT],[PROG])
        self.assertEqual(r["targets"][0]["state"],"qf_selection_verified_offline")
        self.assertFalse(r["dispatch_authorized"])
    def test_pending_never_selections(self):
        r=select_from_snapshot(REG,[R],[T],[CAT],[{**PROG,"pending_review_count":1}])
        self.assertEqual(r["targets"][0]["state"],"blocked_pending_review")
    def test_requires_complete_sibling_progress(self):
        c=copy.deepcopy(CAT)
        pos=c["catalog"]["concepts"][0]["patterns"][0]["possibilities"][0].copy()
        pos["id"]="poss2"
        c["catalog"]["concepts"][0]["patterns"][0]["possibilities"].append(pos)
        r=select_from_snapshot(REG,[R],[T],[c],[PROG])
        self.assertEqual(r["targets"][0]["state"],"blocked_incomplete_qf_progress_snapshot")
if __name__=="__main__":unittest.main()
