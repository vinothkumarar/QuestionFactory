"""Read-only SAVED catalog lookup for the separate Catalog Generator.

No changes to the existing Question Factory pipeline or question bank.
Uses the same SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY already held in
the server-side GitHub Actions environment. Never run in a browser.
"""
import json
import os
import re
import urllib.parse
import urllib.request
import urllib.error
import time

def open_read_with_retry(request, *, timeout=20):
    """Bounded retries for read-only REST calls; never replay a write."""
    if request.get_method() != "GET":
        raise ValueError("Read retry only supports GET")
    for attempt in range(1, 4):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
            exc.close()
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(2 ** attempt)

CODE = re.compile(r"^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$")

def load_active_catalog(subtopic_code, *, url=None, key=None):
    code = str(subtopic_code).strip().upper()
    if not CODE.fullmatch(code):
        raise ValueError("Invalid Master subtopic code")
    url = (url or os.environ.get("SUPABASE_URL", "")).rstrip("/")
    key = key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url.startswith("https://") or not key:
        raise RuntimeError("Server-side Supabase configuration missing")
    # Fail before loading a catalog or spending AI credits if the Master
    # subtopic was archived into the unmatched holding area.
    active_query = urllib.parse.urlencode({
        "select": "id", "code": "eq." + code, "limit": "2",
    })
    active_request = urllib.request.Request(
        url + "/rest/v1/master_active_subtopics?" + active_query,
        headers={"apikey": key, "Authorization": "Bearer " + key,
                 "Accept": "application/json"},
    )
    with open_read_with_retry(active_request, timeout=20) as response:
        active_rows = json.load(response)
    if len(active_rows) != 1:
        raise ValueError("Master subtopic is unmatched, inactive or ambiguous; generation blocked")
    query = urllib.parse.urlencode({
        "select": "subtopic_code,concept_count,qp_count,archetype_count,possibility_count,catalog",
        "subtopic_code": "eq." + code,
        "limit": "1",
    })
    req = urllib.request.Request(
        url + "/rest/v1/question_cire_catalog?" + query,
        headers={"apikey": key, "Authorization": "Bearer " + key,
                 "Accept": "application/json"},
    )
    with open_read_with_retry(req, timeout=20) as response:
        rows = json.load(response)
    if not rows:
        raise LookupError("Catalog not found")
    row = rows[0]
    catalog = row.get("catalog") or {}
    if not isinstance(catalog.get("concepts"), list) or not catalog["concepts"]:
        raise ValueError("Saved catalog is structurally missing concepts")
    # A catalog's review status is advisory; per-possibility eligibility is
    # checked before generation, and questions undergo independent validation.
    return row

def summary(row):
    return {
        "subtopic_code": row["subtopic_code"],
        "status": row.get("catalog", {}).get("_cire_review", {}).get("status", "legacy_saved"),
        "concept_count": row["concept_count"],
        "qp_count": row["qp_count"],
        "archetype_count": row["archetype_count"],
        "possibility_count": row["possibility_count"],
    }
