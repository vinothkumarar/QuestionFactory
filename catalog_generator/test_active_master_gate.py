"""Offline tests: only active standard Master subtopics reach CIRE generation."""
import io
import json
import unittest
from unittest.mock import patch

from catalog_generator.catalog_reader import load_active_catalog


def response(payload):
    return io.BytesIO(json.dumps(payload).encode("utf-8"))


class ActiveMasterGateTests(unittest.TestCase):
    def test_imported_code_fails_before_network_access(self):
        with patch("catalog_generator.catalog_reader.urllib.request.urlopen") as open_url:
            with self.assertRaisesRegex(ValueError, "Invalid Master subtopic code"):
                load_active_catalog("N26L001", url="https://example.supabase.co", key="test")
            open_url.assert_not_called()

    def test_archived_standard_code_is_not_eligible(self):
        with patch("catalog_generator.catalog_reader.urllib.request.urlopen",
                   return_value=response([])) as open_url:
            with self.assertRaisesRegex(ValueError, "unmatched, inactive or ambiguous"):
                load_active_catalog("C16_CH1_ST1", url="https://example.supabase.co", key="test")
            self.assertEqual(open_url.call_count, 1)
            request = open_url.call_args.args[0]
            self.assertIn("/rest/v1/master_active_subtopics?", request.full_url)

    def test_active_standard_code_loads_saved_catalog(self):
        payload = {
            "subtopic_code": "C16_CH1_ST1",
            "concept_count": 1, "qp_count": 1, "archetype_count": 1,
            "possibility_count": 1,
            "catalog": {"concepts": [{"id": "C1", "patterns": []}]},
        }
        with patch("catalog_generator.catalog_reader.urllib.request.urlopen",
                   side_effect=[
                       response([{"id": "123"}]), response([payload])
                   ]) as open_url:
            row = load_active_catalog(
                "C16_CH1_ST1", url="https://example.supabase.co", key="test"
            )
            self.assertEqual(row["subtopic_code"], "C16_CH1_ST1")
            self.assertEqual(open_url.call_count, 2)

    def test_ambiguous_active_lookup_fails_closed(self):
        with patch("catalog_generator.catalog_reader.urllib.request.urlopen",
                   return_value=response([{"id": "1"}, {"id": "2"}])) as open_url:
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                load_active_catalog("P8_CH1_ST1", url="https://example.supabase.co", key="test")
            self.assertEqual(open_url.call_count, 1)


if __name__ == "__main__":
    unittest.main()
