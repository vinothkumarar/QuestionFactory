import copy
import unittest
from eib.recheck import refresh, live_snapshot

ITEMS=[{"code":"P1_CH1_ST1","tracks":["legacy_reconciliation"]},
       {"code":"P1_CH1_ST2","tracks":["exam_reference_mapping"]}]
MISSING={"code":"P1_CH1_ST1","master_active":True,"catalog_present":False}
ACTIVE={"code":"P1_CH1_ST2","master_active":True,"catalog_present":True,
        "catalog_status":"active","synced_at":"v1","source_sha":"s1","possibility_count":2}
ROWS=[MISSING,ACTIVE]
class Tests(unittest.TestCase):
    def test_baseline(self):
        r=refresh(ITEMS,ROWS)
        self.assertEqual(r["summary"],{"awaiting_cire":1,"catalog_available":1})
        self.assertEqual(r["newly_catalog_available"],["P1_CH1_ST2"])
    def test_unchanged(self):
        self.assertEqual(refresh(ITEMS,ROWS,refresh(ITEMS,ROWS))["changed_codes"],[])
    def test_activation(self):
        r=refresh(ITEMS,[{**ACTIVE,"code":"P1_CH1_ST1"},ACTIVE],refresh(ITEMS,ROWS))
        self.assertEqual(r["newly_catalog_available"],["P1_CH1_ST1"])
        self.assertTrue(all(not e["generation_authorized"] for e in r["entries"]))
    def test_catalog_version_change(self):
        r=refresh(ITEMS,[MISSING,{**ACTIVE,"synced_at":"v2"}],refresh(ITEMS,ROWS))
        self.assertEqual(r["changed_codes"],["P1_CH1_ST2"])
        self.assertEqual(r["newly_catalog_available"],[])
    def test_regression(self):
        r=refresh(ITEMS,[MISSING,{**ACTIVE,"catalog_status":"needs_review"}],refresh(ITEMS,ROWS))
        self.assertEqual(r["summary"]["catalog_review"],1)
    def test_incomplete(self):
        with self.assertRaises(ValueError): refresh(ITEMS,[MISSING])
    def test_removed_track(self):
        r=refresh([ITEMS[1]],[ACTIVE],refresh(ITEMS,ROWS))
        self.assertEqual(r["retired_codes"],["P1_CH1_ST1"])
    def test_reference_not_approved(self):
        r=refresh(ITEMS,ROWS)
        self.assertTrue(r["entries"][1]["reference_clearance_required"])
        self.assertFalse(r["entries"][1]["generation_authorized"])
    def test_empty_catalog(self):
        r=refresh(ITEMS,[MISSING,{**ACTIVE,"possibility_count":0}])
        self.assertEqual(r["summary"]["catalog_review"],1)
    def test_live_batched_get_adapter(self):
        calls=[]
        def fake(table,params):
            calls.append((table,params))
            if table=="master_active_subtopics":
                return [{"code":"P1_CH1_ST1","id":"id1"},{"code":"P1_CH1_ST2","id":"id2"}]
            return [{"subtopic_code":"P1_CH1_ST2","subtopic_id":"id2","synced_at":"v1",
                     "source_sha":"s1","possibility_count":2,"catalog":{"_cire_review":{"status":"active"}}}]
        rows=live_snapshot(ITEMS,read_rows=fake,url="https://example.invalid",key="synthetic")
        self.assertEqual(len(calls),2)
        self.assertEqual(refresh(ITEMS,rows)["summary"],{"awaiting_cire":1,"catalog_available":1})
    def test_mapping_mismatch(self):
        def fake(table,params):
            if table=="master_active_subtopics": return [{"code":"P1_CH1_ST2","id":"id2"}]
            return [{"subtopic_code":"P1_CH1_ST2","subtopic_id":"wrong","catalog":{}}]
        r=live_snapshot([ITEMS[1]],read_rows=fake,url="https://example.invalid",key="synthetic")
        self.assertFalse(r[0]["catalog_present"])
    def test_no_config(self):
        with self.assertRaises(ValueError): live_snapshot(ITEMS,read_rows=lambda *a:[],url="http://example.invalid",key="synthetic")
if __name__=="__main__": unittest.main()
