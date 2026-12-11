"""Credit-free regression tests for answer-position and academic-review quality gates."""
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock

from catalog_generator.answer_option_balance import balance_answer_position
from Engine.integration.independent_answer_review import verify_questions


def question(key="A"):
    q = {
        "question_text": "A specimen is loaded: which numerical result is valid?",
        "option_a": "10 N", "option_b": "20 N", "option_c": "30 N", "option_d": "40 N",
        "correct_option": key,
    }
    q["answer"] = q["option_" + key.lower()]
    q["explanation"] = "Calculate from the given conditions."
    return q


class OptionPlacementTests(unittest.TestCase):
    def test_balances_the_least_used_key_and_preserves_all_option_text(self):
        q = question("A")
        counts = Counter({"A": 12, "B": 6, "C": 0, "D": 1})
        old_values = {q["option_" + c] for c in "abcd"}
        result = balance_answer_position(q, counts)
        self.assertEqual(result["to"], "C")
        self.assertEqual(q["correct_option"], "C")
        self.assertEqual(q["option_c"], "10 N")
        self.assertEqual(q["answer"], "10 N")
        self.assertEqual({q["option_" + c] for c in "abcd"}, old_values)
        self.assertEqual(counts["C"], 1)

    def test_successive_single_batches_rotate_least_used_letters(self):
        counts = Counter({"A": 13, "B": 6, "C": 0, "D": 0})
        for i in range(8):
            q = question("A")
            q["question_text"] += str(i)
            balance_answer_position(q, counts)
        self.assertEqual(counts["C"], 4)
        self.assertEqual(counts["D"], 4)

    def test_rejects_bad_answer_without_modifying_options(self):
        q = question()
        q["answer"] = "unrelated"
        old = dict(q)
        with self.assertRaises(ValueError):
            balance_answer_position(q, Counter())
        self.assertEqual(q, old)

    def test_no_change_to_correct_text_when_original_key_is_d(self):
        q = question("D")
        counts = Counter({"A": 3, "B": 5, "C": 6, "D": 10})
        balance_answer_position(q, counts)
        self.assertEqual(q["correct_option"], "A")
        self.assertEqual(q["answer"], q["option_a"])
        self.assertEqual(q["answer"], "40 N")


class AcademicReviewGateTests(unittest.TestCase):
    def test_prompt_checks_assumptions_and_overclaims(self):
        client = Mock()
        client.responses.create.return_value = SimpleNamespace(output_text=(
            '[{"verdict":"pass","computed_answer":"10 N","reason":"consistent"}]'
        ))
        verify_questions(client, [question()], "Physics", "Elasticity", "Stress")
        prompt = client.responses.create.call_args.kwargs["input"]
        self.assertIn("physical and mathematical assumptions", prompt)
        self.assertIn("unsupported causal implications", prompt)
        self.assertIn("physically inconsistent", prompt)
        self.assertIn("exactly one defensible answer", prompt)

    def test_failed_assumption_review_blocks_candidate(self):
        client = Mock()
        client.responses.create.return_value = SimpleNamespace(output_text=(
            '[{"verdict":"fail","computed_answer":"10 N","reason":"uniform stress assumption conflicts with torsion"}]'
        ))
        with self.assertRaisesRegex(RuntimeError, "torsion"):
            verify_questions(client, [question()], "Physics", "Elasticity", "Stress")


if __name__ == "__main__":
    unittest.main()
