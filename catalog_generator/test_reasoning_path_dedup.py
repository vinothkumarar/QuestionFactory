"""Credit-free regression tests for CIRE coverage vs numerical practice depth."""
import unittest
from catalog_generator.catalog_selection import numeric_only_sibling


def possibility(pid, givens, unknown="force", steps="apply Newton law",
                qp="QP1", difficulty="S3"):
    return {
        "possibility_id": pid, "qp_id": qp, "difficulty": difficulty,
        "givens": givens, "unknown": unknown,
        "reasoning_steps": steps,
    }


class ReasoningPathTests(unittest.TestCase):
    def test_numeric_clone_is_not_a_new_coverage_path(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2")
        second = possibility("P2", "mass 10 kg; acceleration 3 m/s2")
        self.assertTrue(numeric_only_sibling(second, [first, second], {"P1": 1}))

    def test_exact_duplicate_catalog_path_is_flagged(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2")
        second = possibility("P2", "mass 5 kg; acceleration 2 m/s2")
        self.assertTrue(numeric_only_sibling(second, [first, second], {"P1": 1}))

    def test_distinct_unknown_remains_eligible(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2")
        second = possibility("P2", "mass 10 kg; acceleration 3 m/s2",
                             unknown="acceleration")
        self.assertFalse(numeric_only_sibling(second, [first, second], {"P1": 1}))

    def test_distinct_inference_remains_for_academic_review(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2",
                            steps="find force from acceleration")
        second = possibility("P2", "mass 10 kg; acceleration 3 m/s2",
                             steps="compare forces and infer inverse ratio")
        self.assertFalse(numeric_only_sibling(second, [first, second], {"P1": 1}))

    def test_no_covered_sibling_does_not_block_first_question(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2")
        second = possibility("P2", "mass 10 kg; acceleration 3 m/s2")
        self.assertFalse(numeric_only_sibling(second, [first, second], {}))

    def test_separate_qp_is_not_deterministically_blocked(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2")
        second = possibility("P2", "mass 10 kg; acceleration 3 m/s2", qp="QP2")
        self.assertFalse(numeric_only_sibling(second, [first, second], {"P1": 1}))

    def test_separate_difficulty_is_not_deterministically_blocked(self):
        first = possibility("P1", "mass 5 kg; acceleration 2 m/s2")
        second = possibility("P2", "mass 10 kg; acceleration 3 m/s2", difficulty="S4")
        self.assertFalse(numeric_only_sibling(second, [first, second], {"P1": 1}))


if __name__ == "__main__":
    unittest.main()
