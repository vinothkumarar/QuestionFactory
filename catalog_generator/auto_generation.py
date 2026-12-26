"""Run catalog-guided generation across existing CIRE difficulty labels.

This orchestrates the existing validated pipeline in bounded <=5-question batches,
rather than changing its academic validators or provenance persistence.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from catalog_generator.catalog_selection import (
    build_catalog_guidance,
    load_saved_catalog_coverage,
    load_possibility_progress,
    numeric_only_sibling,
)

from catalog_generator.coverage_diagnostics import explain_coverage, github_summary_lines
from Engine.integration.visual_question_engine import registered

LEVELS = ("S1", "S2", "S3", "S4")
REPORT_DIR = Path("catalog_generator_auto_reports")


def remaining_by_level(guidance, covered, progress=None, excluded=None):
    grouped = {level: [] for level in LEVELS}
    progress = progress or {}
    excluded = set(excluded or ())
    # Coverage and review holds are per possibility. One sibling per QP
    # in this batch limits spend; a pending sibling cannot block unrelated
    # academic work under the same QP.
    used_qps = {level: set() for level in LEVELS}
    # Prefer the verified original diagram pathway when it is still eligible.
    # All other pathways keep their existing order and validation rules.
    possibilities = guidance["possibilities"]
    if any(registered(p) for p in possibilities):
        possibilities = sorted(possibilities, key=lambda p: not registered(p))
    for possibility in possibilities:
        level = possibility.get("difficulty")
        ids = possibility.get("archetype_ids") or []
        pid = possibility.get("possibility_id")
        qp = possibility.get("qp_id")
        state = progress.get(pid, {})
        if (level in grouped and len(ids) == 1 and ids[0]
                and possibility.get("concept_id") and qp and pid
                and pid not in excluded
                and not covered.get(pid, 0)
                and not numeric_only_sibling(possibility, guidance["possibilities"], covered)
                and qp not in used_qps[level]
                and not int(state.get("pending_review_count") or 0)
                and state.get("coverage_status") != "review_required"):
            grouped[level].append(pid)
            used_qps[level].add(qp)
    return grouped


def main():
    code = os.environ["MASTER_SUBTOPIC_CODE"].strip().upper()
    limit = int(os.environ.get("QUESTION_COUNT", "5"))
    if not 1 <= limit <= 20:
        raise ValueError("Automatic catalog generation target must be 1-20")
    only_level = os.environ.get("CATALOG_ONLY_LEVEL", "").strip().upper()
    if only_level and only_level not in LEVELS:
        raise ValueError("CATALOG_ONLY_LEVEL must be S1, S2, S3 or S4")
    guidance = build_catalog_guidance(code, "S1")
    REPORT_DIR.mkdir(exist_ok=True)
    saved_total = 0
    batches = []
    skipped_review = set()
    failed_this_run = set()
    critical_failure = False
    # Credit-free preflight lets users know BEFORE any generation calls if\n    # coverage is blocked or already complete.\n    preflight = explain_coverage(guidance, load_saved_catalog_coverage(code),\n                                 load_possibility_progress(code))\n    print(json.dumps({"auto_coverage_preflight": preflight}, ensure_ascii=False), flush=True)\n    if preflight["eligible_count"] == 0:\n        print("AUTO COVERAGE STOPPED: " + preflight["message"], flush=True)\n    # Coverage is queried again after every batch, so previously saved paths
    # cannot accidentally be reused in later batches.
    for level in LEVELS:
        if only_level and level != only_level:
            continue
        while saved_total < limit:
            before = load_saved_catalog_coverage(code)
            progress = load_possibility_progress(code)
            skipped_review.update(pid for pid, row in progress.items()
                                  if row.get("coverage_status") == "review_required")
            remaining = remaining_by_level(guidance, before, progress, failed_this_run)[level]
            if not remaining:
                break
            batch_size = min(1 if level == "S4" else 5, limit - saved_total, len(remaining))
            selected = remaining[:batch_size]
            # Do not spend generation tokens on known deterministic diagrams.
            # Isolate registered visual paths from ordinary text batches.
            if registered({"possibility_id":selected[0]}):
                selected=[selected[0]]
                batch_size=1
            env = {**os.environ,
                   "QUESTION_DIFFICULTY": level,
                   "QUESTION_COUNT": str(batch_size),
                   "CATALOG_GUIDED": "true",
                   "CATALOG_LIVE_ENABLED": "true",
                   "CATALOG_BATCH_ID": str(len(batches)+1),
                   "CATALOG_AUTO_SKIP_REVIEW": "true",
                   "CATALOG_AUTO_EXCLUDE_IDS": json.dumps(sorted(failed_this_run)),
                   "CATALOG_AUTO_INCLUDE_IDS": json.dumps(selected),
                   "UNIQUENESS_MAX_ATTEMPTS": "3",
                   "OPENAI_TIMEOUT_SECONDS": str(max(180, int(float(os.environ.get("OPENAI_TIMEOUT_SECONDS", "90"))))) if level == "S4" else os.environ.get("OPENAI_TIMEOUT_SECONDS", "90")}
            print(json.dumps({"auto_batch_start": {
                "subtopic": code, "difficulty": level,
                "requested": batch_size, "remaining_level_paths": len(remaining)}}), flush=True)
            print(json.dumps({"progress":"batch_pipeline_started","difficulty":level,"batch_number":len(batches)+1,"saved_so_far":saved_total,"target":limit}),flush=True)
            report = Path("catalog_generator_run_report.json")
            report.unlink(missing_ok=True)  # never trust a prior child report
            result = subprocess.run(
                [sys.executable, "-m", "Engine.integration.master_syllabus_pilot"],
                env=env, check=False)
            child_report = None
            if report.is_file():
                child_report = json.loads(report.read_text(encoding="utf-8"))
                shutil.copy2(report, REPORT_DIR / f"{level}_{len(batches)+1}.json")
                report.unlink()
            after = load_saved_catalog_coverage(code)
            newly_covered = sum(
                1 for path in selected
                if not before.get(path, 0) and after.get(path, 0))
            # Each successful atomic save must increase the covered count of
            # a distinct target. Keep failed paths available for later retry.
            saved_total += newly_covered
            # Do not re-attempt any failed target within this same run.
            # Already-saved targets are excluded naturally by fresh DB coverage.
            failed_this_run.update(pid for pid in selected
                                   if not after.get(pid, 0))
            item = {"difficulty": level, "requested": batch_size,
                    "newly_covered": newly_covered,
                    "selected_possibility_ids": selected,
                    "deferred_possibility_ids": [pid for pid in selected if not after.get(pid, 0)],
                    "exit_code": result.returncode}
            batches.append(item)
            print(json.dumps({"auto_batch_result": item}), flush=True)
            # Finish all unattempted paths at this difficulty even when this
            # group produced zero accepted questions. Each rejected possibility
            # already got its bounded attempts in the child; never retry it here.
            # A crash or unverified write is different: fail closed.
            if (result.returncode != 0 or not isinstance(child_report, dict)
                    or child_report.get("persistence", {}).get("failed", 0)):
                critical_failure = True
                break
            # A one-question visual pilot must never silently substitute a text
            # question or spend again if the deterministic template is rejected.
            if limit == 1 and registered({"possibility_id":selected[0]}) and not newly_covered:
                break
        if critical_failure or (limit == 1 and batches and registered({"possibility_id":batches[-1]["selected_possibility_ids"][0]}) and not batches[-1]["newly_covered"]):
            break
    after = load_saved_catalog_coverage(code)
    final_progress = load_possibility_progress(code)
    skipped_review.update(pid for pid,row in final_progress.items()
                          if row.get("coverage_status") == "review_required")
    remaining = remaining_by_level(guidance, after, final_progress)
    diagnosis = explain_coverage(guidance, after, final_progress,
                                 failed_ids=failed_this_run)
    summary = {"subtopic_code": code, "requested_max": limit,
               "newly_covered": saved_total, "batches": batches,
               "review_required_skipped": len(skipped_review),
               "failed_targets_deferred_this_run": len(failed_this_run),
               "uncovered_by_difficulty": {k: len(v) for k,v in remaining.items()},
               "coverage_decision": diagnosis["status"],
               "user_message": diagnosis["message"],
               "eligibility_breakdown": diagnosis,
               "note": "Coverage complete is not evidence of saturation."}
    (REPORT_DIR / "auto_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    if failed_this_run:
        diagnosis = {**diagnosis, "status": "generation_failed_retryable" if critical_failure else "completed_with_exceptions",
                     "message": f"{len(failed_this_run)} uncovered possibility(s) deferred. Previously saved questions remain intact; review these paths separately. Other eligible paths were processed unless the requested target was met or a critical failure interrupted work.",
                     "retryable_possibility_ids": sorted(failed_this_run)}
        summary["coverage_decision"] = diagnosis["status"]
        summary["user_message"] = diagnosis["message"]
        summary["eligibility_breakdown"] = diagnosis
        (REPORT_DIR / "auto_summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    # Visible on the GitHub Actions run page even when zero questions are generated.
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as report:
            report.write("\n".join(
                github_summary_lines(code, limit, saved_total, diagnosis)
            ) + "\n")
    if diagnosis["eligible_count"] == 0 and not failed_this_run:
        print("AUTO COVERAGE STOPPED: " + diagnosis["message"], flush=True)
    print(json.dumps({"auto_generation_summary": summary}, ensure_ascii=False), flush=True)
    # The coordinator completing its loop does not mean questions were saved.
    # Make GitHub fail on a failed child process; preserve detailed reports.
    if critical_failure:
        print("AUTO GENERATION FAILED: one or more question generation batches failed; see report.", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

