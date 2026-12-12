"""Controlled chapter-level Question Factory runner using existing pilot validation.

Runs one subtopic per child process. Defaults to dry-run; publication never occurs.
"""
import json
from pathlib import Path
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request


def main():
    chapter = os.environ.get("MASTER_CHAPTER_CODE", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", chapter):
        raise ValueError("MASTER_CHAPTER_CODE must be a valid canonical chapter code")
    all_subtopics = os.environ.get("ALL_SUBTOPICS", "false").lower() in ("true", "1", "yes")
    limit = int(os.environ.get("SUBTOPIC_LIMIT", "5"))
    offset = int(os.environ.get("SUBTOPIC_OFFSET", "0"))
    count = int(os.environ.get("QUESTION_COUNT", "5"))
    difficulty = os.environ.get("QUESTION_DIFFICULTY", "S1").strip().upper()
    round_number = int(os.environ.get("GENERATION_ROUND", "1"))
    if not 1 <= round_number <= 1000:
        raise ValueError("GENERATION_ROUND must be between 1 and 1000")
    if difficulty not in ("S1", "S2", "S3", "S4"):
        raise ValueError("Invalid QUESTION_DIFFICULTY")
    if not 1 <= limit <= 20 or not 1 <= count <= 20 or not 0 <= offset <= 10000:
        raise ValueError("Limits must be between 1 and 20")
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    headers = {"apikey": key, "Authorization": "Bearer " + key}
    def get(path):
        request = urllib.request.Request(base + "/rest/v1/" + path, headers=headers)
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.load(response)
    chapters = get("chapters?code=eq." + urllib.parse.quote(chapter, safe="") + "&select=id,code")
    if len(chapters) != 1:
        raise RuntimeError("Chapter not uniquely found in Master Syllabus")
    query = ("master_active_subtopics?chapter_id=eq." + chapters[0]["id"] +
             "&select=id,code,subtopic_name&order=code.asc")
    if all_subtopics:
        subtopics = []
        page_offset = offset
        while True:
            batch = get(query + "&limit=500&offset=" + str(page_offset))
            subtopics.extend(batch)
            if len(batch) < 500:
                break
            page_offset += len(batch)
    else:
        subtopics = get(query + "&limit=" + str(limit) + "&offset=" + str(offset))
    if not subtopics:
        raise RuntimeError("No Master Syllabus subtopics found")
    expected = os.environ.get("EXPECTED_FIRST_SUBTOPIC", "").strip()
    if expected and subtopics[0]["code"] != expected:
        raise RuntimeError(f"Wrong target: expected first subtopic {expected}, got {subtopics[0]['code']}. Nothing generated.")
    dry_run = os.environ.get("DRY_RUN", "true").lower() not in ("false", "0", "no")
    print(json.dumps({"chapter": chapter, "subtopics": [s["code"] for s in subtopics],
                      "per_subtopic": count, "offset": offset, "expected_first": expected, "dry_run": dry_run}), flush=True)
    results = []
    report_path = Path("artifacts/question_factory_run_summary.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    def write_checkpoint():
        completed = sum(r["passed"] and r["pending"] == 0 for r in results)
        checkpoint = {"schema_version": 2, "chapter": chapter, "round": round_number,
                      "difficulty": difficulty, "dry_run": dry_run,
                      "offset": offset, "requested_subtopics": len(subtopics),
                      "processed_subtopics": len(results), "completed_subtopics": completed,
                      "next_offset": offset + len(results),
                      "incomplete_subtopics": [r["subtopic"] for r in results if not r["passed"] or r["pending"] > 0],
                      "subtopics": results}
        report_path.write_text(json.dumps(checkpoint, indent=2), encoding="utf-8")
    write_checkpoint()
    for st in subtopics:
        env = os.environ.copy()
        env["MASTER_SUBTOPIC_CODE"] = st["code"]
        env["QUESTION_COUNT"] = str(count)
        env["DRY_RUN"] = "true" if dry_run else "false"
        print("START SUBTOPIC:", st["code"], flush=True)
        result = subprocess.run([sys.executable, "-m", "Engine.integration.master_syllabus_pilot"],
                                env=env, check=False, capture_output=True, text=True)
        if result.stdout:
            print(result.stdout, flush=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, flush=True)
        payload = None
        for line in result.stdout.splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("result") in (
                "drafts_inserted", "validated_dry_run", "no_unique_questions", "no_valid_drafts"):
                payload = row
        accepted = int(payload.get("count", 0)) if payload else 0
        results.append({"subtopic": st["code"], "passed": result.returncode == 0,
                        "requested": count, "accepted": accepted,
                        "pending": count - accepted,
                        "result": payload.get("result") if payload else "error",
                        "metrics": payload.get("metrics", {}) if payload else {}})
        write_checkpoint()
        if result.returncode:
            print("SUBTOPIC FAILED: continuing to next independent subtopic", file=sys.stderr, flush=True)
    # Machine-readable run report; upload as a GitHub Actions artifact.
    # In dry-run, accepted means validated only, not inserted.
    totals = {"requested": count * len(results),
              "validated_or_inserted": sum(r["accepted"] for r in results),
              "pending": sum(r["pending"] for r in results),
              "failed_subtopics": sum(not r["passed"] for r in results),
              "generated_candidates": sum(r["metrics"].get("generated_candidates", 0) for r in results),
              "format_rejected": sum(r["metrics"].get("format_rejected", 0) for r in results),
              "duplicates_rejected": sum(r["metrics"].get("duplicates_rejected", 0) for r in results),
              "answer_rejected": sum(r["metrics"].get("answer_rejected", 0) for r in results),
              "validator_rejected": sum(r["metrics"].get("validator_rejected", 0) for r in results),
              "dry_run": dry_run, "chapter": chapter, "difficulty": difficulty,
              "round": round_number, "offset": offset,
              "next_offset": offset + len(results),
              "processed_subtopics": len(results),
              "completed_subtopics": sum(r["passed"] and r["pending"] == 0 for r in results),
              "incomplete_subtopics": [r["subtopic"] for r in results if not r["passed"] or r["pending"] > 0],
              "subtopics": results}
    report_path = Path("artifacts/question_factory_run_summary.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(totals, indent=2), encoding="utf-8")
    print("RUN REPORT:", str(report_path), flush=True)
    print("BULK SUMMARY:", json.dumps(results), flush=True)
    print("CHAPTER TOTALS:", json.dumps({"requested": count * len(results),
          "accepted": sum(r["accepted"] for r in results),
          "pending": sum(r["pending"] for r in results),
          "dry_run": dry_run}), flush=True)
    if any(not r["passed"] for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
