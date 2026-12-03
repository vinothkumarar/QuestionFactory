"""No-network, no-credit checks for catalog guidance and dry-run wiring."""
import unittest
from unittest.mock import patch
from catalog_generator.catalog_selection import build_catalog_guidance, select_targets, check_target_identity

class CatalogSelectionTests(unittest.TestCase):
    @patch("catalog_generator.catalog_selection.load_active_catalog")
    def test_qp_possibility_is_not_multiplied_by_archetypes(self, load):
        load.return_value = {
            "subtopic_code": "U10_CH3_ST1",
            "catalog": {"concepts": [{
                "id": "C1", "name": "Derivative", "patterns": [{
                    "id": "QP1", "description": "Limit definition",
                    "archetypes": [{"id": "A1", "name": "Direct"},
                                   {"id": "A2", "name": "Reverse"}],
                    "possibilities": [{"id": "P1", "givens": "f(x)",
                                       "unknown": "f'(x)",
                                       "reasoning_steps": "limit"}]
                }]
            }]}
        }
        result = build_catalog_guidance("U10_CH3_ST1")
        self.assertEqual(len(result["possibilities"]), 1)
        self.assertEqual(result["possibilities"][0]["archetype_ids"], ["A1", "A2"])
        self.assertEqual(result["possibilities"][0]["possibility_id"], "P1")

    def test_target_selection_and_identity(self):
        guidance={"difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A2"],
             "possibility_id":"P2","difficulty":"S2"},
            {"concept_id":"C3","qp_id":"QP3","archetype_ids":["A3","A4"],
             "possibility_id":"P3","difficulty":"S1"}]}
        targets=select_targets(guidance,2)
        self.assertEqual([t["possibility_id"] for t in targets],["P1","P1"])
        self.assertTrue(check_target_identity({
            "catalog_concept_id":"C1","catalog_qp_id":"QP1",
            "catalog_archetype_id":"A1","catalog_possibility_id":"P1"
        },targets[0]))
        self.assertFalse(check_target_identity({
            "catalog_concept_id":"C1","catalog_qp_id":"QP1",
            "catalog_archetype_id":"A1","catalog_possibility_id":"P999"
        },targets[0]))

    def test_no_difficulty_match_fails_closed(self):
        with self.assertRaises(ValueError):
            select_targets({"difficulty":"S4","possibilities":[{
                "concept_id":"C1","qp_id":"QP1","possibility_id":"P1",
                "archetype_ids":["A1"],"difficulty":"S1"}]},1)

    def test_reject_unsupported_difficulty(self):
        with self.assertRaises(ValueError):
            build_catalog_guidance("U10_CH3_ST1", "S5")

if __name__ == "__main__":
    unittest.main()
