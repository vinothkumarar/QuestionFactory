"""Offline regression tests: no database or OpenAI access."""
import unittest

from catalog_generator.candidate_format import (
    missing_or_invalid_fields, normalize_reasoning_metadata, option_errors,
    REQUIRED_FIELDS,
)


class CandidateFormatTests(unittest.TestCase):
    def complete(self):
        result = {field: "valid" for field in REQUIRED_FIELDS}
        result.update(option_a="one", option_b="two", option_c="three",
                      option_d="four", correct_option="A", answer="one")
        return result

    def test_structured_fields_from_rejected_run_are_preserved(self):
        q = self.complete()
        q["possibility_givens"] = {"initial_distance": "3 m", "new_distance": "6 m"}
        q["possibility_reasoning_steps"] = [
            "Apply the inverse-square law.", "Find the ratio (3/6)^2."
        ]
        normalize_reasoning_metadata(q)
        self.assertFalse(missing_or_invalid_fields(q))
        self.assertIn("3 m", q["possibility_givens"])
        self.assertIn("1. Apply", q["possibility_reasoning_steps"])
        self.assertIn("2. Find", q["possibility_reasoning_steps"])

    def test_invalid_types_remain_invalid(self):
        q = self.complete()
        q["possibility_reasoning_steps"] = [None]
        self.assertEqual(missing_or_invalid_fields(normalize_reasoning_metadata(q)),
                         ["possibility_reasoning_steps"])

    def test_exact_missing_fields(self):
        q = self.complete()
        q["concept_definition"] = ""
        q["possibility_unknown"] = None
        self.assertEqual(missing_or_invalid_fields(q),
                         ["concept_definition", "possibility_unknown"])

    def test_never_change_answer_options_or_question(self):
        q = self.complete()
        before = {k:q[k] for k in ("question_text", "answer", "correct_option", "option_a")}
        normalize_reasoning_metadata(q)
        self.assertEqual(before, {k:q[k] for k in before})
        self.assertEqual(option_errors(q), [])

    def test_bad_answer_remains_rejected(self):
        q = self.complete()
        q["answer"] = "wrong"
        self.assertIn("answer does not match selected option", option_errors(q))

    def test_duplicate_options_rejected(self):
        q = self.complete()
        q["option_b"] = "one"
        self.assertIn("options are repeated", option_errors(q))


if __name__ == "__main__":
    unittest.main()
