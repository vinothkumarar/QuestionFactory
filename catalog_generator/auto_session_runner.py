"""Bounded, resumable CIRE catalog auto-run coordinator.

Only callable from a GitHub Actions workflow using service-role credentials.
A session is created by authenticated Admin Edge Function; all progress is
stored in Supabase. Each call to the existing Question Factory generates at
most one question. Paid execution must be enabled by the workflow gate.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from catalog_generator.catalog_reader import load_active_catalog
from catalog_generator.catalog_selection import load_saved_catalog_coverage

SESSION_ID_PATTERN = re.compile(r"^[0-9a-fA-F-]{36}$")
DIFFICULTIES = ("S1", "S2", "S3", "S4")


def request(method, table, params=None, payload=None):
    base = os.environ["SUPABASE_URL"].rstrip("/")
    secret = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    url = base + "/rest/v1/" + table
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"apikey": secret, "Authorization": "Bearer " + secret,
               "Content-Type": "application/json", "Prefer": "return=representation"}
    req = urllib.request.Request(
        url, headers=headers, method=method,
        data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            return json.loads(response.read() or b"[]")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            "Supabase " + method + " " + table + " failed HTTP " + str(exc.code)
            + ": " + exc.read().decode("utf8", errors="replace")[:250]) from exc


def session_row(session_id):
    rows = request("GET", "catalog_generation_sessions",
                   {"select": "*", "id": "eq." + session_id, "limit": "1"})
    if len(rows) != 1:
        raise RuntimeError("Auto-run session not found")
    return rows[0]


def update_session(session_id, fields, *, expected_status=None):
    params = {"id": "eq." + session_id}
    if expected_status:
        params["status"] = "eq." + expected_status
    fields["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return request("PATCH", "catalog_generation_sessions", params, fields)


def eligible_paths(catalog, difficulties):
    paths = []
    for concept in catalog.get("concepts", []):
        for pattern in concept.get("patterns", []):
            archetypes = pattern.get("archetypes", [])
            if len(archetypes) != 1:
                continue  # fail closed for ambiguous ID mappings
            for possibility in pattern.get("possibilities", []):
                if (str(possibility.get("status", "generated")).lower() not in {"redundant", "needs_correction", "invalid", "rejected", "blocked", "saturated", "disabled", "quarantined"}
                        and possibility.get("difficulty") in difficulties
                        and concept.get("id") and pattern.get("id")
                        and possibility.get("id") and archetypes[0].get("id")):
                    paths.append((possibility["difficulty"], possibility["id"]))
    return sorted(paths, key=lambda item: DIFFICULTIES.index(item[0]))


def next_target(paths, saved_counts, attempted):
    # First exhaust unused catalog possibilities. Once all are covered,
    # stop for review; coverage is not evidence of true saturation.
    for difficulty, possibility_id in paths:
        if saved_counts.get(possibility_id, 0) == 0 and possibility_id not in attempted:
            return difficulty, possibility_id
    return None


def process(session_id, *, launch_timeout_sec=540):
    session = session_row(session_id)
    if session["status"] != "queued":
        raise RuntimeError("Session must be queued; an existing running session cannot be claimed again")
    if session["mode"] != "live":
        raise RuntimeError("Automatic runner currently supports live draft mode only")
    if session["batch_size"] != 1:
        raise RuntimeError("Safety gate: only one question per automatic batch")
    if not 1 <= session["max_batches"] <= 20:
        raise RuntimeError("Invalid batch ceiling")
    if not 1 <= session["max_questions"] <= 100:
        raise RuntimeError("Invalid question ceiling")
    difficulties = [s for s in DIFFICULTIES if s in session["selected_difficulties"]]
    if not difficulties:
        raise RuntimeError("No valid selected difficulties")
    code = session["subtopic_code"]
    if not re.fullmatch(r"[A-Z0-9_]{3,60}", code):
        raise RuntimeError("Invalid Master subtopic")
    review = load_active_catalog(code)["catalog"]
    # Reconcile legacy questions before spending credits on new generation.
    from catalog_generator.reconcile_existing_questions import reconcile
    from catalog_generator.catalog_selection import assert_legacy_reconciled
    reconcile(code, maximum=100)
    assert_legacy_reconciled(code, url=os.environ["SUPABASE_URL"], key=os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    paths = eligible_paths(review, difficulties)
    if not paths:
        raise RuntimeError("No eligible catalog possibilities")
    claimed = update_session(session_id, {"status": "running"}, expected_status="queued")
    if len(claimed) != 1:
        return {"status": "not_claimed"}
    output_dir = Path("auto_run_reports")
    output_dir.mkdir(exist_ok=True)
    last_progress = dict(session.get("progress") or {})
    attempted = set(last_progress.get("attempted_possibilities", []))
    history = list(last_progress.get("history", []))
    started = time.monotonic()
    status = "running"
    while True:
        session = session_row(session_id)
        if session["status"] != "running":
            status = session["status"]
            break
        if session["completed_batches"] >= session["max_batches"] or session["saved_count"] >= session["max_questions"]:
            status = "paused" if session["completed_batches"] >= session["max_batches"] else "completed"
            break
        if time.monotonic() - started > launch_timeout_sec:
            status = "paused"
            break
        coverage = load_saved_catalog_coverage(
            code, url=os.environ["SUPABASE_URL"],
            key=os.environ["SUPABASE_SERVICE_ROLE_KEY"])
        target = next_target(paths, coverage, attempted)
        if target is None:
            # Exhausting today's attempt list is not saturation if any
            # possibility remains uncovered (e.g. failed question attempts).
            remaining=[pid for _,pid in paths if coverage.get(pid,0)==0]
            status = "paused" if remaining else "coverage_review"
            if remaining:
                update_session(session_id, {
                    "last_error":"Uncovered catalog possibilities remain after attempted batches; review failures before resuming."
                })
            break
        level, possibility_id = target
        env = dict(os.environ)
        env.update({"MASTER_SUBTOPIC_CODE": code, "QUESTION_COUNT": "1",
                    "QUESTION_DIFFICULTY": level, "CATALOG_GUIDED": "true",
                    "CATALOG_TARGET_POSSIBILITY_ID": possibility_id,
                    "DRY_RUN": "false", "CATALOG_LIVE_ENABLED": "true"})
        batch_index = session["completed_batches"] + 1
        completed = subprocess.run(
            [sys.executable, "-m", "Engine.integration.master_syllabus_pilot"],
            env=env, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=240, check=False)
        (output_dir / ("batch_" + str(batch_index) + ".log")).write_text(
            completed.stdout[-45000:], encoding="utf-8")
        report_file = Path("catalog_generator_run_report.json")
        report = None
        if report_file.exists():
            try:
                report = json.loads(report_file.read_text(encoding="utf-8"))
            finally:
                report_file.rename(output_dir / ("batch_" + str(batch_index) + ".json"))
        # Successful DB inserts are the source of truth, even if the process
        # exits nonzero after saving. Never repeat a question based only on exit.
        after = load_saved_catalog_coverage(
            code, url=os.environ["SUPABASE_URL"],
            key=os.environ["SUPABASE_SERVICE_ROLE_KEY"])
        newly_saved = max(0, after.get(possibility_id, 0) - coverage.get(possibility_id, 0))
        newly_saved = min(1, newly_saved)
        attempted.add(possibility_id)
        from catalog_generator.catalog_selection import load_possibility_progress
        current_progress=load_possibility_progress(code,url=os.environ["SUPABASE_URL"],key=os.environ["SUPABASE_SERVICE_ROLE_KEY"])
        item=current_progress.get(possibility_id,{})
        history.append({"batch": batch_index, "difficulty": level,
                        "possibility_id": possibility_id,
                        "saved": newly_saved,
                        "rejected_count":item.get("rejected_count",0),
                        "coverage_status":item.get("coverage_status","uncovered"),
                        "exit_code": completed.returncode})
        history = history[-100:]
        fresh = session_row(session_id)
        patch = {
            "completed_batches": max(fresh["completed_batches"], batch_index),
            "generated_count": fresh["generated_count"] + (1 if report and report.get("metrics", {}).get("generated_candidates", 0) else 0),
            "saved_count": fresh["saved_count"] + newly_saved,
            "failed_count": fresh["failed_count"] + (0 if newly_saved else 1),
            "progress": {"attempted_possibilities": sorted(attempted), "history": history,
                         "last_batch": batch_index},
            "last_error": completed.stdout[-250:] if completed.returncode else None,
        }
        update_session(session_id, patch)
        if not newly_saved and completed.returncode != 0:
            status = "paused"  # stop spending when an unexpected failure occurs
            break
    fresh = session_row(session_id)
    if fresh["status"] == "running":
        update_session(session_id, {"status": status})
    result = {"session_id": session_id, "status": status,
              "saved_count": fresh["saved_count"],
              "completed_batches": fresh["completed_batches"]}
    (output_dir / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result), flush=True)
    return result


def main():
    session_id = os.environ.get("CATALOG_AUTO_SESSION_ID", "")
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        raise ValueError("CATALOG_AUTO_SESSION_ID must be a UUID")
    try:
        process(session_id)
    except Exception as exc:
        print(json.dumps({"auto_runner_error": str(exc)[:400]}), file=sys.stderr, flush=True)
        try:
            current=session_row(session_id)
            if current["status"] in ("queued", "running"):
                update_session(session_id, {
                    "status":"failed", "last_error":str(exc)[:350]
                },expected_status=current["status"])
        except Exception as status_error:
            print("Could not store runner failure: "+str(status_error)[:250],file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
