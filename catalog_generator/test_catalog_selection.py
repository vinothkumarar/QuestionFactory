"""No-network, no-credit checks for catalog guidance and dry-run wiring."""
import unittest
from catalog_generator.test_neet_quality import ReviewTest
from catalog_generator.test_neet_visuals import NeetVisualTests
from unittest.mock import patch
from catalog_generator.catalog_selection import build_catalog_guidance, select_targets, check_target_identity, assess_saturation, numeric_only_sibling

class CatalogSelectionTests(unittest.TestCase):
    def setUp(self):
        self.progress_patch = patch("catalog_generator.catalog_selection.load_possibility_progress", return_value={})
        self.progress_patch.start()
        self.addCleanup(self.progress_patch.stop)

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

    @patch("catalog_generator.catalog_selection.load_active_catalog")
    def test_saved_unreviewed_catalog_remains_eligible(self, load):
        load.return_value = {
            "subtopic_code": "P7_CH2_ST1",
            "catalog": {
                "_cire_review": {"status": "needs_correction"},
                "concepts": [{"id": "C1", "name": "Pressure", "patterns": [{
                    "id": "QP1", "description": "Apply pressure",
                    "archetypes": [{"id": "A1", "name": "Direct"}],
                    "possibilities": [
                        {"id": "P1", "difficulty": "S1", "status": "generated",
                         "givens": "force area", "unknown": "pressure", "reasoning_steps": ["P=F/A"]},
                        {"id": "P2", "difficulty": "S1", "status": "redundant",
                         "givens": "force area", "unknown": "pressure", "reasoning_steps": ["P=F/A"]},
                        {"id": "P3", "difficulty": "S1", "status": "invalid",
                         "givens": "force", "unknown": "pressure", "reasoning_steps": ["missing area"]},
                    ]
                }]}]
            }
        }
        guidance = build_catalog_guidance("P7_CH2_ST1")
        self.assertEqual([v["possibility_id"] for v in guidance["possibilities"]], ["P1"])
        self.assertEqual(select_targets(guidance, 1)[0]["possibility_id"], "P1")

    def test_target_selection_and_identity(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A2"],
             "possibility_id":"P2","difficulty":"S2"},
            {"concept_id":"C3","qp_id":"QP3","archetype_ids":["A3","A4"],
             "possibility_id":"P3","difficulty":"S1"}]}
        targets=select_targets(guidance,2)
        self.assertEqual([t["possibility_id"] for t in targets],["P1"])
        self.assertTrue(check_target_identity({
            "catalog_concept_id":"C1","catalog_qp_id":"QP1",
            "catalog_archetype_id":"A1","catalog_possibility_id":"P1"
        },targets[0]))
        self.assertFalse(check_target_identity({
            "catalog_concept_id":"C1","catalog_qp_id":"QP1",
            "catalog_archetype_id":"A1","catalog_possibility_id":"P999"
        },targets[0]))

    def test_saved_coverage_prioritizes_uncovered_target(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A2"],
             "possibility_id":"P2","difficulty":"S1"},
            {"concept_id":"C3","qp_id":"QP3","archetype_ids":["A3"],
             "possibility_id":"P3","difficulty":"S1"}]}
        targets=select_targets(guidance,3,{"P1":2})
        self.assertEqual([t["possibility_id"] for t in targets],["P2","P3"])

    def test_full_coverage_not_saturation(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"}],
            "saturation_status":"open","academic_verified":False,
            "unexplored_reasoning":[]}
        assessment=assess_saturation(guidance,{"P1":1})
        self.assertEqual(assessment["status"],"coverage_complete_review_required")
        with self.assertRaisesRegex(ValueError,"No eligible uncovered"):
            select_targets(guidance,1,{"P1":1})

    def test_unverified_catalog_cannot_claim_saturated(self):
        guidance={"difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"}],
            "saturation_status":"saturated","academic_verified":False,
            "unexplored_reasoning":[]}
        self.assertNotEqual(assess_saturation(guidance,{"P1":1})["status"],"saturated")

    def test_no_difficulty_match_fails_closed(self):
        with self.assertRaises(ValueError):
            select_targets({"difficulty":"S4","possibilities":[{
                "concept_id":"C1","qp_id":"QP1","possibility_id":"P1",
                "archetype_ids":["A1"],"difficulty":"S1"}]},1)

    def test_reject_unsupported_difficulty(self):
        with self.assertRaises(ValueError):
            build_catalog_guidance("U10_CH3_ST1", "S5")


    @patch.dict("os.environ", {"CATALOG_AUTO_SKIP_REVIEW": "true",
                              "CATALOG_AUTO_EXCLUDE_IDS": '["P3"]'})
    @patch("catalog_generator.catalog_selection.load_possibility_progress")
    def test_auto_excludes_review_and_previous_failed_targets(self, progress):
        progress.return_value = {
            "P1": {"coverage_status": "review_required"},
            "P2": {"coverage_status": "uncovered"},
            "P3": {"coverage_status": "uncovered"}}
        guidance = {"subtopic_code": "P7_CH2_ST9", "difficulty": "S2",
                    "possibilities": [
                        {"concept_id": "C1", "qp_id": "QP1", "archetype_ids": ["A1"],
                         "possibility_id": pid, "difficulty": "S2"}
                        for pid in ("P1", "P2", "P3")]}
        self.assertEqual([p["possibility_id"] for p in select_targets(guidance, 3)], ["P2"])

    def test_automatic_runner_skips_review_required(self):
        from catalog_generator.auto_generation import remaining_by_level
        guidance = {"possibilities": [
            {"concept_id": "C1", "qp_id": "QP1", "archetype_ids": ["A1"],
             "possibility_id": pid, "difficulty": "S2"}
            for pid in ("P1", "P2", "P3")]}
        statuses = {"P1": {"coverage_status": "review_required"},
                    "P2": {"coverage_status": "uncovered"},
                    "P3": {"coverage_status": "covered"}}
        grouped = remaining_by_level(guidance, {"P3": 1}, statuses)
        self.assertEqual(grouped["S2"], ["P2"])


    def test_saved_sibling_does_not_block_uncovered_possibility(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P2","difficulty":"S1"},
            {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A2"],
             "possibility_id":"P3","difficulty":"S1"}]}
        selected=select_targets(guidance,3,{"P1":1})
        self.assertEqual([v["possibility_id"] for v in selected],["P2","P3"])

    def test_auto_runner_selects_uncovered_sibling_after_saved_question(self):
        from catalog_generator.auto_generation import remaining_by_level
        guidance={"possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P2","difficulty":"S1"}]}
        self.assertEqual(remaining_by_level(guidance,{"P1":1},{})["S1"],["P2"])

    def test_only_one_sibling_selected_in_same_batch(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":p,"difficulty":"S1"} for p in ("P1","P2")]}
        self.assertEqual(len(select_targets(guidance,2)),1)

    def test_pending_review_sibling_blocks_qp(self):
        from catalog_generator.auto_generation import remaining_by_level
        guidance={"possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P2","difficulty":"S1"},
            {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A1"],
             "possibility_id":"P3","difficulty":"S1"}]}
        states={"P1":{"pending_review_count":3},"P2":{},"P3":{}}
        self.assertEqual(remaining_by_level(guidance,{},states)["S1"],["P2","P3"])

    def test_uniqueness_prompt_allows_distinct_tasks_using_same_law(self):
        import json
        from Engine.integration.reasoning_uniqueness import find_reasoning_duplicates
        class DummyResponse:
            output_text = json.dumps({"duplicates":[]})
        class DummyResponses:
            def create(self, model, input):
                self.prompt = input
                return DummyResponse()
        class DummyClient:
            responses = DummyResponses()
        client = DummyClient()
        result = find_reasoning_duplicates(
            client,
            [{"question_text":"Given two gravitational forces, determine their ratio with both mass and distance changing."}],
            [{"question_text":"Calculate gravitational attraction of two point masses at a distance."}])
        self.assertEqual(result["rejected_indices"], [])
        self.assertIn("shared equation", client.responses.prompt)
        self.assertIn("superficial copy", client.responses.prompt)

    def test_skip_only_numerical_clone_of_saved_possibility(self):
        options = [
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S2",
             "givens":"Mass1 = 5 kg, Mass2 = 10 kg, Distance = 2 m",
             "unknown":"Gravitational force"},
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P2","difficulty":"S2",
             "givens":"Mass1 = 1000 kg, Mass2 = 500 kg, Distance = 10 m",
             "unknown":"Gravitational force"},
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P3","difficulty":"S2",
             "givens":"Mass1 = 5 kg, Mass2 = 10 kg, Distance changes after force measurement",
             "unknown":"Ratio of forces"}]
        self.assertTrue(numeric_only_sibling(options[1],options,{"P1":1}))
        self.assertFalse(numeric_only_sibling(options[2],options,{"P1":1}))
        guide={"subtopic_code":"TEST_ST","difficulty":"S2","possibilities":options}
        self.assertEqual([v["possibility_id"] for v in select_targets(guide,3,{"P1":1})],["P3"])
        from catalog_generator.auto_generation import remaining_by_level
        self.assertEqual(remaining_by_level(guide,{"P1":1},{})["S2"],["P3"])

    def test_numeric_clone_not_blocked_before_first_question(self):
        options=[{"qp_id":"QP1","possibility_id":"P1","difficulty":"S2",
                  "unknown":"Field strength","givens":"Mass = 5 kg, Distance = 2 m"},
                 {"qp_id":"QP1","possibility_id":"P2","difficulty":"S2",
                  "unknown":"Field strength","givens":"Mass = 8 kg, Distance = 3 m"}]
        self.assertFalse(numeric_only_sibling(options[1],options,{}))

    def test_pending_review_is_possibility_scoped_for_all_subjects(self):
        from catalog_generator.auto_generation import remaining_by_level
        for subject, suffix in (("physics", "P"), ("chemistry", "C"), ("mathematics", "M")):
            with self.subTest(subject=subject):
                guidance={"subtopic_code":suffix+"1_CH1_ST1","difficulty":"S3",
                          "possibilities":[
                    {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
                     "possibility_id":"reviewed","difficulty":"S3","unknown":"value",
                     "givens":"input x"},
                    {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
                     "possibility_id":"independent","difficulty":"S3","unknown":"different value",
                     "givens":"input y"}]}
                progress={"reviewed":{"coverage_status":"review_required","pending_review_count":2},
                          "independent":{"coverage_status":"uncovered","pending_review_count":0}}
                with patch.dict("os.environ", {"CATALOG_PREFLIGHT_SKIP_PENDING":"true",
                                               "CATALOG_AUTO_SKIP_REVIEW":"true",
                                               "CATALOG_AUTO_EXCLUDE_IDS":""}):
                    with patch("catalog_generator.catalog_selection.load_possibility_progress",
                               return_value=progress):
                        chosen=select_targets(guidance,2)
                self.assertEqual([p["possibility_id"] for p in chosen],["independent"])
                self.assertEqual(remaining_by_level(guidance,{},progress)["S3"],["independent"])

    def test_coverage_complete_does_not_claim_academic_saturation_across_subjects(self):
        for subject in ("Physics","Chemistry","Mathematics"):
            with self.subTest(subject=subject):
                guidance={"difficulty":"S3","saturation_status":"open",
                          "academic_verified":False,"unexplored_reasoning":[],
                          "possibilities":[{"possibility_id":subject+"1","difficulty":"S3",
                                            "archetype_ids":["A1"]}]}
                outcome=assess_saturation(guidance,{subject+"1":1})
                self.assertEqual(outcome["status"],"coverage_complete_review_required")

    def test_numeric_variants_reach_academic_review_instead_of_auto_rejection(self):
        import json
        from Engine.integration.reasoning_uniqueness import (
            find_reasoning_duplicates, question_skeleton)
        original="Calculate F for masses 5 kg and 10 kg separated by 2 m."
        variant="Calculate F for masses 1000 kg and 500 kg separated by 10 m."
        self.assertNotEqual(question_skeleton(original),question_skeleton(variant))
        class Response:
            output_text=json.dumps({"duplicates":[]})
        class Responses:
            def __init__(self): self.called=0
            def create(self, model, input):
                self.called+=1
                return Response()
        class Client:
            def __init__(self): self.responses=Responses()
        client=Client()
        outcome=find_reasoning_duplicates(
            client,[{"question_text":variant}],[{"question_text":original}])
        self.assertEqual(outcome["rejected_indices"],[])
        self.assertEqual(client.responses.called,1)

    def test_identical_question_is_still_blocked_deterministically(self):
        import json
        from Engine.integration.reasoning_uniqueness import find_reasoning_duplicates
        stem="Calculate F for masses 5 kg and 10 kg separated by 2 m."
        class Response:
            output_text=json.dumps({"duplicates":[]})
        class Responses:
            def create(self, model, input): return Response()
        class Client:
            responses=Responses()
        result=find_reasoning_duplicates(
            Client(),[{"question_text":stem}],[{"question_text":stem}])
        self.assertEqual(result["rejected_indices"],[0])

    def test_practice_depth_reuses_covered_possibility_without_expanding_coverage(self):
        from unittest.mock import patch
        for subject in ("P","C","M"):
            with self.subTest(subject=subject):
                guidance={"subtopic_code":subject+"1_CH1_ST1","difficulty":"S3",
                          "saturation_status":"open","academic_verified":False,
                          "possibilities":[
                    {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
                     "possibility_id":"P1","difficulty":"S3"},
                    {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A2"],
                     "possibility_id":"P2","difficulty":"S3"},
                    {"concept_id":"C3","qp_id":"QP3","archetype_ids":["A3"],
                     "possibility_id":"P3","difficulty":"S3"}]}
                covered={"P1":3,"P2":1}
                with patch.dict("os.environ",{"CATALOG_PREFLIGHT_SKIP_PENDING":"false",
                                               "CATALOG_AUTO_SKIP_REVIEW":"false",
                                               "CATALOG_AUTO_EXCLUDE_IDS":""}):
                    selected=select_targets(guidance,3,covered,generation_mode="practice")
                    fresh=select_targets(guidance,3,covered)
                self.assertEqual([p["possibility_id"] for p in selected],["P2","P1"])
                self.assertEqual([p["possibility_id"] for p in fresh],["P3"])
                before=assess_saturation(guidance,covered)
                after=assess_saturation(guidance,{"P1":3,"P2":2})
                self.assertEqual(before["covered"],after["covered"])
                self.assertEqual(after["practice_depth"]["additional_questions"],3)
                self.assertEqual(after["practice_depth"]["capacity"],"unassessed")
                self.assertEqual(after["status"],"open")

    def test_practice_does_not_override_pending_review_or_claim_saturation(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S2","saturation_status":"saturated",
                  "academic_verified":True,"unexplored_reasoning":[],
                  "possibilities":[
                    {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
                     "possibility_id":"P1","difficulty":"S2"},
                    {"concept_id":"C2","qp_id":"QP2","archetype_ids":["A2"],
                     "possibility_id":"P2","difficulty":"S2"}]}
        covered={"P1":1,"P2":1}
        progress={"P1":{"pending_review_count":1},"P2":{"pending_review_count":0}}
        with patch.dict("os.environ",{"CATALOG_PREFLIGHT_SKIP_PENDING":"true",
                                       "CATALOG_AUTO_SKIP_REVIEW":"false",
                                       "CATALOG_AUTO_EXCLUDE_IDS":""}):
            with patch("catalog_generator.catalog_selection.load_possibility_progress",
                       return_value=progress):
                chosen=select_targets(guidance,2,covered,generation_mode="practice")
        self.assertEqual([p["possibility_id"] for p in chosen],["P2"])
        self.assertEqual(assess_saturation(guidance,covered)["status"],"saturated")

    def test_practice_requires_covered_paths_and_valid_mode(self):
        guidance={"subtopic_code":"TEST_ST","difficulty":"S1","possibilities":[
            {"concept_id":"C1","qp_id":"QP1","archetype_ids":["A1"],
             "possibility_id":"P1","difficulty":"S1"}]}
        with self.assertRaisesRegex(ValueError,"No covered eligible"):
            select_targets(guidance,1,{},generation_mode="practice")
        with self.assertRaisesRegex(ValueError,"Generation mode"):
            select_targets(guidance,1,{},generation_mode="unknown")

class GenerationRecoveryTests(unittest.TestCase):
    def test_read_only_retry(self):
        import urllib.request
        import urllib.error
        from catalog_generator.catalog_reader import open_read_with_retry
        request=urllib.request.Request("https://example.invalid")
        with patch("urllib.request.urlopen",side_effect=[urllib.error.HTTPError(request.full_url,502,"temporary",{},None),urllib.error.URLError("temporary"),"ok"]) as read, patch("time.sleep"):
            self.assertEqual(open_read_with_retry(request),"ok")
            self.assertEqual(read.call_count,3)
        with patch("urllib.request.urlopen") as read:
            with self.assertRaises(ValueError):
                open_read_with_retry(urllib.request.Request(request.full_url,method="POST"))
            read.assert_not_called()

    def test_retry_exhausted_path_does_not_block_sibling(self):
        from catalog_generator.auto_generation import remaining_by_level
        guidance={"possibilities":[
            {"concept_id":"C","qp_id":"Q","archetype_ids":["A"],"possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C","qp_id":"Q","archetype_ids":["A"],"possibility_id":"P2","difficulty":"S1"}]}
        self.assertEqual(remaining_by_level(guidance,{},excluded={"P1"})["S1"],["P2"])

    def test_auto_continues_zero_then_partial_and_stops_on_critical(self):
        import json, os, tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from catalog_generator import auto_generation as auto
        guidance={"possibilities":[
            {"concept_id":"C","qp_id":"Q","archetype_ids":["A"],"possibility_id":"P1","difficulty":"S1"},
            {"concept_id":"C","qp_id":"Q","archetype_ids":["A"],"possibility_id":"P2","difficulty":"S1"},
            {"concept_id":"C","qp_id":"R","archetype_ids":["A"],"possibility_id":"P3","difficulty":"S2"},
            {"concept_id":"C","qp_id":"S","archetype_ids":["A"],"possibility_id":"P4","difficulty":"S3"}]}
        for critical in (False,True):
            covered={}; seen=[]
            def child(*args,env,**kwargs):
                selected=json.loads(env["CATALOG_AUTO_INCLUDE_IDS"])
                seen.extend(selected)
                self.assertEqual(env["UNIQUENESS_MAX_ATTEMPTS"],"3")
                if selected==["P2"]:
                    covered["P2"]=1
                Path("catalog_generator_run_report.json").write_text(json.dumps({"persistence":{"failed":0}}))
                return SimpleNamespace(returncode=1 if critical and selected==["P3"] else 0)
            cwd=os.getcwd()
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    os.chdir(tmp)
                    with patch.dict(os.environ,{"MASTER_SUBTOPIC_CODE":"P1_CH1_ST1","QUESTION_COUNT":"4","CATALOG_ONLY_LEVEL":"","GITHUB_STEP_SUMMARY":str(Path(tmp)/"step_summary.md")}), patch.object(auto,"build_catalog_guidance",return_value=guidance), patch.object(auto,"load_saved_catalog_coverage",side_effect=lambda code:dict(covered)), patch.object(auto,"load_possibility_progress",return_value={}), patch.object(auto.subprocess,"run",side_effect=child):
                        if critical:
                            with self.assertRaises(SystemExit):
                                auto.main()
                        else:
                            auto.main()
                    summary=json.loads((auto.REPORT_DIR/"auto_summary.json").read_text())
                    self.assertEqual(summary["newly_covered"],1)
                    self.assertEqual(summary["coverage_decision"],"generation_failed_retryable" if critical else "completed_with_exceptions")
                    step_summary=(Path(tmp)/"step_summary.md").read_text()
                    self.assertIn("New reasoning paths covered in this run: 1",step_summary)
                    self.assertIn("generation failed this run",step_summary)
                    self.assertEqual(seen,["P1","P2","P3"] if critical else ["P1","P2","P3","P4"])
                finally:
                    os.chdir(cwd)

if __name__ == "__main__":
    unittest.main()
