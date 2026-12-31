"""EIB resumable read-only catalog watcher. No generation or database writes."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlencode, urlparse
from urllib.request import Request

from eib.planner import CODE, add_unique

VERSION_KEYS = ("master_active", "catalog_present", "catalog_status",
                "synced_at", "source_sha", "possibility_count")

def valid_codes(items):
    rows = add_unique(items, "code")
    if not rows or any(not CODE.fullmatch(c) for c in rows):
        raise ValueError("Invalid watchlist subtopic code")
    for row in rows.values():
        tracks = row.get("tracks")
        if not isinstance(tracks, list) or not tracks or any(t not in
                ("legacy_reconciliation", "exam_reference_mapping") for t in tracks):
            raise ValueError("Invalid watchlist track")
    return rows

def status(row):
    if row.get("master_active") is not True:
        return "master_mapping_review"
    if row.get("catalog_present") is not True:
        return "awaiting_cire"
    count = row.get("possibility_count")
    if (row.get("catalog_status") != "active" or type(count) is not int or count <= 0
            or not row.get("synced_at")):
        return "catalog_review"
    return "catalog_available"

def refresh(items, snapshot, previous=None):
    """Recalculate only changed checkpoint entries; never authorize publication."""
    targets = valid_codes(items)
    seen = add_unique(snapshot, "code")
    if set(seen) != set(targets):
        raise ValueError("Incomplete or unexpected snapshot; checkpoint unchanged")
    if previous is not None:
        if previous.get("schema_version") != 1:
            raise ValueError("Unsupported checkpoint")
        prior = add_unique(previous["entries"], "code")
    else:
        prior = {}
    entries, changed, new_ready, retired = [], [], [], []
    for code, item in sorted(targets.items()):
        snapshot_row = seen[code]
        current = status(snapshot_row)
        tracks = sorted(set(item["tracks"]))
        version = {k:snapshot_row.get(k) for k in VERSION_KEYS}
        old = prior.get(code)
        same = old is not None and old.get("version") == version and old.get("tracks") == tracks
        entry = {"code":code, "tracks":tracks, "version":version,
                 "catalog_state":current,
                 "next_action":("review_existing_legacy_and_or_reference_mapping"
                                if current == "catalog_available" else current),
                 "reference_clearance_required":"exam_reference_mapping" in tracks,
                 "generation_authorized":False, "change":"unchanged" if same else "changed"}
        if not same:
            changed.append(code)
            if current == "catalog_available" and (old is None or old.get("catalog_state") != "catalog_available"):
                new_ready.append(code)
        entries.append(entry)
    for code in sorted(set(prior)-set(targets)):
        retired.append(code)
    return {"schema_version":1, "schema_purpose":"read_only_review_checkpoint",
            "entries":entries, "retired_codes":sorted(set(retired) | set((previous or {}).get("retired_codes", [])) - set(targets)),
            "summary":dict(Counter(e["catalog_state"] for e in entries)),
            "changed_codes":changed, "newly_catalog_available":new_ready,
            "generation_calls":0, "database_writes":0}

def live_snapshot(items, *, read_rows=None, url=None, key=None):
    """Batch GET using existing QF read-only retry; credentials only server-side."""
    targets = valid_codes(items)
    url = (url or os.environ.get("SUPABASE_URL", "")).rstrip("/")
    key = key or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    parsed = urlparse(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path or parsed.query or parsed.fragment or not key):
        raise ValueError("Server-side Supabase configuration missing or invalid")
    if read_rows is None:
        from catalog_generator.catalog_reader import open_read_with_retry
        def read_rows(table, params):
            req = Request(url+"/rest/v1/"+table+"?"+urlencode(params),
                          headers={"apikey":key,"Authorization":"Bearer "+key,
                                   "Accept":"application/json"},method="GET")
            with open_read_with_retry(req,timeout=30) as response:
                return json.load(response)
    results = []
    codes = sorted(targets)
    for start in range(0,len(codes),40):
        group = codes[start:start+40]
        filter_value = "in.("+",".join(group)+")"
        masters = add_unique(read_rows("master_active_subtopics", {
            "select":"id,code","code":filter_value,"limit":100}),"code")
        catalogs = add_unique(read_rows("question_cire_catalog", {
            "select":"subtopic_code,subtopic_id,synced_at,source_sha,possibility_count,catalog",
            "subtopic_code":filter_value,"limit":100}),"subtopic_code")
        if set(masters)-set(group) or set(catalogs)-set(group):
            raise ValueError("Unexpected rows in catalog GET")
        for code in group:
            m = masters.get(code)
            c = catalogs.get(code)
            # Fail closed on a mismatching subtopic ID rather than silently mapping by text.
            if m is not None and not m.get("id"):
                raise ValueError("Invalid Master subtopic identity")
            if c and m and c.get("subtopic_id") != m.get("id"):
                c = None
            cat=(c or {}).get("catalog")
            review=cat.get("_cire_review") if isinstance(cat,dict) else None
            results.append({"code":code,"master_active":m is not None,
                            "catalog_present":c is not None,
                            "catalog_status":review.get("status") if isinstance(review,dict) else None,
                            **{k:(c or {}).get(k) for k in ("synced_at","source_sha","possibility_count")}})
    return results

def write_checkpoint(path, result):
    # Single private worker only; exclusive lock prevents concurrent overwrites
    # in main. Atomic replacement preserves last successful checkpoint on failure.
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".eib-checkpoint-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(result,f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--watchlist",type=Path,required=True)
    group=ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--snapshot",type=Path)
    group.add_argument("--live",action="store_true")
    ap.add_argument("--checkpoint",type=Path,required=True)
    ap.add_argument("--poll-count",type=int,default=1)
    ap.add_argument("--interval",type=int,default=300)
    args=ap.parse_args()
    if not 1<=args.poll_count<=20 or args.interval<60 or (args.snapshot and args.poll_count!=1):
        ap.error("Live polling only: 1–20 polls and interval >=60 seconds")
    if args.checkpoint.resolve() in {p.resolve() for p in (args.watchlist,args.snapshot) if p}:
        ap.error("Checkpoint must not overwrite inputs")
    items=json.loads(args.watchlist.read_text())["items"]
    args.checkpoint.parent.mkdir(parents=True,exist_ok=True)
    lock=args.checkpoint.with_name(args.checkpoint.name+".lock")
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        os.close(fd)
        for i in range(args.poll_count):
            snapshot=(live_snapshot(items) if args.live else json.loads(args.snapshot.read_text()))
            previous=json.loads(args.checkpoint.read_text()) if args.checkpoint.exists() else None
            result=refresh(items,snapshot,previous)
            write_checkpoint(args.checkpoint,result)
            print(json.dumps({"summary":result["summary"],"changed":len(result["changed_codes"]),
                              "newly_catalog_available":len(result["newly_catalog_available"]),
                              "generation_calls":0,"database_writes":0}),flush=True)
            if i+1<args.poll_count: time.sleep(args.interval)
    finally:
        lock.unlink()

if __name__=="__main__": main()
