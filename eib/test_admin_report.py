import unittest
from eib.admin_report import make_report
class Tests(unittest.TestCase):
    def test_minimal_report_and_private_fields_excluded(self):
        i={"schema_version":1,"records":[{"id":"x","exam":"JEE Main","year":2025,"permission_evidence":"private"}]}
        o={"schema_version":1,"observations":[{"locator":"Q1","abstract_skill":"inference","question":"private"}]}
        c={"schema_version":1,"entries":[{"code":"P1_CH1_ST1","catalog_state":"awaiting_cire","version":{"source_sha":"private"}}]}
        r=make_report(i,o,c,{"targets":[{"target_id":"t","state":"blocked_reference","reviewer_id":"private"}]})
        self.assertFalse(r["dispatch_authorized"])
        self.assertEqual(len(r["references"]),1)
        self.assertNotIn("permission_evidence",r["references"][0])
        self.assertNotIn("question",r["observations"][0])
        self.assertNotIn("version",r["watchlist"][0])
        self.assertNotIn("reviewer_id",r["intents"][0])
    def test_bad_schema(self):
        with self.assertRaises(ValueError): make_report({},{"schema_version":1},{"schema_version":1})
if __name__=="__main__":unittest.main()
