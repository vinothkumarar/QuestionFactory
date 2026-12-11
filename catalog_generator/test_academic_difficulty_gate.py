"""Credit-free regression tests for the independent difficulty gate.

No API key, Supabase connection, or real model calls are needed.
"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from Engine.integration.independent_answer_review import verify_questions


def sample_question():
    return {
        "question_text": "A sample undergoes a thermodynamic change. Find the work.",
        "option_a": "10 J", "option_b": "20 J",
        "option_c": "30 J", "option_d": "40 J",
        "correct_option": "B", "answer": "20 J",
        "explanation": "Use the physically justified work relation.",
    }


def reviewer_result(difficulty, depth, *, verdict="pass"):
    return json.dumps([{
        "verdict": verdict,
        "computed_answer": "20 J",
        "reason": "The stated assumptions yield 20 J.",
        "assessed_difficulty": difficulty,
        "reasoning_depth": depth,
        "difficulty_reason": "The reasoning consists of " + depth + " inference.",
    }])


def client_with_response(raw):
    client = Mock()
    client.responses.create.return_value = SimpleNamespace(output_text=raw)
    return client


class DifficultyReviewGateTests(unittest.TestCase):
    def verify(self, raw, requested_difficulty):
        client = client_with_response(raw)
        return verify_questions(
            client, [sample_question()], "Physics", "Thermodynamics",
            "Work Done by Gas", requested_difficulty=requested_difficulty,
        )

    def test_s4_requires_nonroutine_reasoning(self):
        with self.assertRaisesRegex(RuntimeError, "Difficulty mismatch"):
            self.verify(reviewer_result("S1", "direct"), "S4")

    def test_s3_rejects_direct_formula_substitution(self):
        with self.assertRaisesRegex(RuntimeError, "Difficulty mismatch"):
            self.verify(reviewer_result("S3", "direct"), "S3")

    def test_s4_accepts_independently_supported_nonroutine(self):
        result = self.verify(reviewer_result("S4", "nonroutine"), "S4")
        self.assertEqual(result[0]["assessed_difficulty"], "S4")

    def test_s3_accepts_supported_multistep(self):
        result = self.verify(reviewer_result("S3", "multistep"), "S3")
        self.assertEqual(result[0]["reasoning_depth"], "multistep")

    def test_missing_evidence_is_rejected(self):
        incomplete = json.dumps([{
            "verdict": "pass", "computed_answer": "20 J", "reason": "OK",
            "assessed_difficulty": "S4",
        }])
        with self.assertRaisesRegex(RuntimeError, "incomplete difficulty"):
            self.verify(incomplete, "S4")

    def test_fail_verdict_remains_blocked(self):
        with self.assertRaisesRegex(RuntimeError, "rejected"):
            self.verify(reviewer_result("S4", "nonroutine", verdict="fail"), "S4")

    def test_existing_callers_remain_compatible_without_requested_level(self):
        client = client_with_response(
            '[{"verdict":"pass","computed_answer":"20 J","reason":"consistent"}]'
        )
        result = verify_questions(
            client, [sample_question()], "Physics", "Thermodynamics", "Work"
        )
        self.assertEqual(len(result), 1)

    def test_invalid_level_is_rejected_without_model_call(self):
        client = client_with_response(reviewer_result("S4", "nonroutine"))
        with self.assertRaisesRegex(ValueError, "Requested difficulty"):
            verify_questions(
                client, [sample_question()], "Physics", "Thermodynamics",
                "Work", requested_difficulty="Advanced+",
            )
        client.responses.create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
