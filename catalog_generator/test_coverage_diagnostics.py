"""Credit-free tests for clear AUTO coverage stops and candidate review hints."""
import unittest
from catalog_generator.coverage_diagnostics import explain_coverage, github_summary_lines


def possibility(pid, qp, givens, *, difficulty="S1", unknown="force"):
    return {
        "possibility_id": pid, "concept_id": "C1", "qp_id": qp,
        "difficulty": difficulty, "archetype_ids": ["A1"],
        "givens": givens, "unknown": unknown,
    }


class CoverageDiagnosticsTests(unittest.TestCase):
    def test_equivalent_numbers_are_review_candidates_not_saturated(self):
        paths = [
            possibility("P1", "QP1", "mass 4 kg at 3 m"),
            possibility("P2", "QP1", "mass 8 kg at 6 m"),
        ]
        result = explain_coverage({"possibilities": paths}, {"P1": 1})
        self.assertEqual(result["eligible_count"], 0)
        self.assertEqual(result["counts_by_reason"]["possible_equivalent_reasoning"], 1)
        self.assertEqual(result["catalog_review_candidate_ids"], ["P2"])
        self.assertFalse(result["academic_saturation_claimed"])
        self.assertIn("Do not retry", result["message"])

    def test_distinct_path_is_eligible(self):
        paths = [possibility("P1", "QP1", "mass 4 kg at 3 m"),
                 possibility("P3", "QP2", "mass 8 kg at 6 m")]
        result = explain_coverage({"possibilities": paths}, {"P1": 1})
        self.assertEqual(result["eligible_count"], 1)
        self.assertEqual(result["status"], "eligible_paths_available")

    def test_pending_review_blocks_only_the_affected_path(self):
        paths = [possibility("P1", "QP1", "A"), possibility("P2", "QP2", "B")]
        progress = {"P1": {"pending_review_count": 2}}
        result = explain_coverage({"possibilities": paths}, {}, progress)
        self.assertEqual(result["counts_by_reason"]["pending_candidate_review"], 1)
        self.assertEqual(result["eligible_count"], 1)

    def test_coverage_complete_is_not_saturation(self):
        paths = [possibility("P1", "QP1", "A")]
        result = explain_coverage({"possibilities": paths}, {"P1": 1})
        self.assertEqual(result["status"], "coverage_complete_not_saturated")
        self.assertIn("Do not retry", result["message"])
        self.assertFalse(result["academic_saturation_claimed"])

    def test_bad_catalog_path_needs_review(self):
        path = possibility("P1", "QP1", "A")
        path["archetype_ids"] = []
        result = explain_coverage({"possibilities": [path]}, {})
        self.assertEqual(result["counts_by_reason"]["catalog_structure_needs_review"], 1)
        self.assertEqual(result["eligible_count"], 0)

    def test_summary_names_reason_and_count(self):
        diagnosis = explain_coverage({"possibilities": [possibility("P1","QP1","A")]}, {})
        msg = "\n".join(github_summary_lines("P6_CH1_ST1",4,0,diagnosis))
        self.assertIn("P6_CH1_ST1", msg)
        self.assertIn("4", msg)
        self.assertIn("eligible", msg)


if __name__ == "__main__":
    unittest.main()
