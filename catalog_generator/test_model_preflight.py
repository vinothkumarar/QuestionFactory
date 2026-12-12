"""No-API, no-token regression coverage for model preflight and AUTO status."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from catalog_generator.model_preflight import configured_models, check_models
from catalog_generator import auto_generation


class ModelPreflightTests(unittest.TestCase):
    def test_default_generation_and_review_models_match(self):
        self.assertEqual(configured_models({}),
                         {"generation": "gpt-6.1-sol", "review": "gpt-6.1-sol"})

    def test_independent_review_model_is_checked(self):
        selected = configured_models({
            "OPENAI_MODEL": "gpt-6.1-sol", "REVIEW_MODEL": "gpt-6.2-sol"
        })
        client = Mock()
        client.models.retrieve.side_effect = lambda name: SimpleNamespace(id=name)
        self.assertEqual(check_models(client, selected),
                         ["gpt-6.1-sol", "gpt-6.2-sol"])
        self.assertEqual(client.models.retrieve.call_count, 2)

    def test_reused_model_checked_once(self):
        client = Mock()
        client.models.retrieve.return_value = SimpleNamespace(id="gpt-6.1-sol")
        check_models(client, configured_models({}))
        client.models.retrieve.assert_called_once_with("gpt-6.1-sol")

    def test_old_model_is_rejected_before_call(self):
        with self.assertRaisesRegex(RuntimeError, "deprecated"):
            configured_models({"OPENAI_MODEL": "gpt-5"})

    def test_review_model_unavailable_fails_closed(self):
        client = Mock()
        client.models.retrieve.side_effect = [
            SimpleNamespace(id="gpt-6.1-sol"),
            RuntimeError("model_not_found"),
        ]
        selected = configured_models({
            "OPENAI_MODEL": "gpt-6.1-sol", "REVIEW_MODEL": "unknown-model"
        })
        with self.assertRaisesRegex(RuntimeError, "unknown-model"):
            check_models(client, selected)

    def test_wrong_retrieved_id_rejected(self):
        client = Mock()
        client.models.retrieve.return_value = SimpleNamespace(id="unrelated")
        with self.assertRaisesRegex(RuntimeError, "different model ID"):
            check_models(client, configured_models({}))


class AutoFailureStatusTests(unittest.TestCase):
    def test_generation_subprocess_failure_fails_workflow_after_report(self):
        guidance = {
            "subtopic_code": "C16_CH1_ST1",
            "difficulty": "S1",
            "possibilities": [{
                "concept_id": "CON1", "qp_id": "QP1",
                "possibility_id": "POS1", "difficulty": "S1",
                "archetype_ids": ["ARC1"],
                "givens": "boron configuration", "unknown": "valence electrons",
            }],
        }
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {
                "MASTER_SUBTOPIC_CODE": "C16_CH1_ST1",
                "QUESTION_COUNT": "1", "GITHUB_STEP_SUMMARY": "",
            }), patch.object(auto_generation, "REPORT_DIR", Path(folder)), \
                 patch.object(auto_generation, "build_catalog_guidance", return_value=guidance), \
                 patch.object(auto_generation, "load_saved_catalog_coverage", return_value={}), \
                 patch.object(auto_generation, "load_possibility_progress", return_value={}), \
                 patch.object(auto_generation.subprocess, "run",
                              return_value=SimpleNamespace(returncode=1)):
                with self.assertRaises(SystemExit) as caught:
                    auto_generation.main()
            self.assertEqual(caught.exception.code, 1)
            self.assertTrue((Path(folder) / "auto_summary.json").exists())


if __name__ == "__main__":
    unittest.main()
