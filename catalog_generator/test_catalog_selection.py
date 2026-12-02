"""No-network, no-credit checks for catalog guidance and dry-run wiring."""
import unittest
from unittest.mock import patch
from catalog_generator.catalog_selection import build_catalog_guidance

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

    def test_reject_unsupported_difficulty(self):
        with self.assertRaises(ValueError):
            build_catalog_guidance("U10_CH3_ST1", "S5")

if __name__ == "__main__":
    unittest.main()
