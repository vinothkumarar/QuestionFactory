"""Offline coverage and scheduling tests. Never call OpenAI or write to Supabase."""
import unittest
from catalog_generator.auto_session_runner import eligible_paths, next_target


class AutoSessionTests(unittest.TestCase):
    def setUp(self):
        self.catalog={"concepts":[{"id":"C1","patterns":[
            {"id":"QP1","archetypes":[{"id":"A1"}],"possibilities":[
                {"id":"P1","difficulty":"S1"},
                {"id":"P2","difficulty":"S1"},
                {"id":"P3","difficulty":"S2"}]},
            {"id":"QP2","archetypes":[{"id":"A2"},{"id":"A3"}],
             "possibilities":[{"id":"P4","difficulty":"S1"}]}
        ]}]}

    def test_only_selected_difficulties_and_unambiguous_archetypes(self):
        self.assertEqual(eligible_paths(self.catalog,["S1"]),[("S1","P1"),("S1","P2")])
        self.assertEqual(eligible_paths(self.catalog,["S1","S2"]),[
            ("S1","P1"),("S1","P2"),("S2","P3")])

    def test_skip_already_covered(self):
        paths=eligible_paths(self.catalog,["S1","S2"])
        self.assertEqual(next_target(paths,{"P1":1},set()),("S1","P2"))

    def test_failed_paths_not_repeated_during_same_session(self):
        paths=eligible_paths(self.catalog,["S1"])
        self.assertEqual(next_target(paths,{},{"P1"}),("S1","P2"))

    def test_full_coverage_stops_for_review_not_saturated(self):
        paths=eligible_paths(self.catalog,["S1"])
        self.assertIsNone(next_target(paths,{"P1":2,"P2":1},set()))


if __name__ == "__main__":
    unittest.main()
