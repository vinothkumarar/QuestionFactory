"""EIB offline adapter for canonical QuestionFactory CIRE catalog exports.

Inputs are reviewed abstract patterns and an existing catalog export; no original
paper text, network requests, production writes, generation or promotion.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

LEVELS = {"S1", "S2", "S3", "S4"}
CODE = re.compile(r"^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$")
INELIGIBLE = {"redundant", "needs_correction", "invalid", "rejected", "blocked",
              "saturated", "disabled", "quarantined"}
FIELDS = {"pattern_id", "reference_id", "subtopic_code", "concept_id", "qp_id",
          "givens", "unknown", "reasoning_steps", "difficulty"}
SIGNATURE_FIELDS = ("givens", "unknown", "reasoning_steps")

def canonical(value):
    # Preserve mathematical operators and digits; normalize case/spaces only.
    return " ".join(value.casefold().split())

def signature(obj):
    givens, unknown, steps = (obj.get(k) for k in SIGNATURE_FIELDS)
    if not all(isinstance(v, str) and v.strip() for v in (givens, unknown)):
        return None
    # Current CIRE rows store reasoning_steps as ordered JSON arrays;
    # older exports use a single string. A one-step list is equivalent to
    # a single string, but order and boundaries in multi-step lists matter.
    if isinstance(steps, str):
        steps = [steps]
    if not isinstance(steps, list) or not steps or not all(
            isinstance(v, str) and v.strip() for v in steps):
        return None
    return canonical(givens), canonical(unknown), tuple(canonical(v) for v in steps)

def is_https(value):
    if not isinstance(value, str):
        return False
    u = urlparse(value)
    return u.scheme == "https" and bool(u.hostname) and not u.username and not u.password

def reference_allowed(ref, sources):
    # These are declarations in admin-reviewed input, not authenticated proof.
    # Never auto-approve based on source availability or website URL.
    source = sources.get(ref.get("source_id"), {})
    year = ref.get("year")
    return (ref.get("permission_status") == "approved_for_internal_pattern_analysis"
            and ref.get("verification_status") == "verified"
            and ref.get("exam") == source.get("exam")
            and type(year) is int and year in source.get("target_years", [])
            and is_https(ref.get("document_url"))
            and all(isinstance(ref.get(k), str) and ref[k].strip() for k in
                    ("permission_evidence", "reviewer_id", "document_id", "locator"))
            and source.get("id") != "bitsat")

def catalog_index(row):
    code = row.get("subtopic_code")
    cat = row.get("catalog", {})
    if not isinstance(code, str) or not CODE.fullmatch(code) or not isinstance(cat, dict):
        raise ValueError("Invalid canonical catalog export")
    if (cat.get("_cire_review", {}).get("status") != "active"
            or not isinstance(cat.get("concepts"), list) or not cat["concepts"]):
        raise ValueError("Catalog not active or structurally missing")
    index = {}
    for c in cat["concepts"]:
        for q in c.get("patterns", []):
            key = (c.get("id"), q.get("id"))
            if not all(isinstance(x, str) and x for x in key) or key in index:
                raise ValueError("Ambiguous concept/QP identifiers")
            index[key] = q.get("possibilities", [])
    return code, index

def add_unique(rows, field):
    result = {}
    for row in rows:
        key = row.get(field)
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("Missing or duplicate " + field)
        result[key] = row
    return result

def plan(registry, references, patterns, catalog_rows):
    if registry.get("schema_version") != 1:
        raise ValueError("Unsupported source registry")
    sources = add_unique(registry["sources"], "id")
    refs = add_unique(references, "reference_id")
    catalogs = add_unique(catalog_rows, "subtopic_code")
    add_unique(patterns, "pattern_id")
    report = []
    seen = set()
    for p in patterns:
        out = {"pattern_id":p["pattern_id"], "status":"blocked_invalid_pattern",
               "matched_possibility_ids":[], "generation_authorized":False}
        report.append(out)
        if (set(p) != FIELDS or not all(isinstance(p[k], str) and p[k].strip()
                for k in FIELDS - {"reasoning_steps"}) or signature(p) is None):
            continue
        if not CODE.fullmatch(p["subtopic_code"]) or p["difficulty"] not in LEVELS:
            continue
        if not reference_allowed(refs.get(p["reference_id"], {}), sources):
            out["status"] = "blocked_reference"
            continue
        row = catalogs.get(p["subtopic_code"])
        if not row:
            out["status"] = "blocked_missing_catalog"
            continue
        try:
            _, index = catalog_index(row)
        except ValueError:
            out["status"] = "blocked_catalog_review"
            continue
        sig = signature(p)
        k = (p["subtopic_code"], p["concept_id"], p["qp_id"], sig)
        out["checkpoint_key"] = hashlib.sha256(json.dumps(k).encode()).hexdigest()
        if k in seen:
            out["status"] = "duplicate_pattern_review"
            continue
        seen.add(k)
        possibilities = index.get((p["concept_id"], p["qp_id"]))
        if possibilities is None:
            out["status"] = "review_new_concept_or_qp"
            continue
        matches = [x for x in possibilities if signature(x) == sig]
        if len(matches) > 1:
            out["status"] = "review_ambiguous_catalog_match"
        elif not matches:
            out["status"] = ("review_catalog_signature_structure"
                             if any(signature(x) is None for x in possibilities)
                             else "review_potential_gap")
        else:
            m = matches[0]
            if isinstance(m.get("id"), str) and m["id"]:
                out["matched_possibility_ids"] = [m["id"]]
            if not out["matched_possibility_ids"] or m.get("difficulty") != p["difficulty"] or m.get("status", "").casefold() in INELIGIBLE:
                out["status"] = "review_existing_match"
            elif m.get("question_codes"):
                out["status"] = "existing_match_has_question_codes"
            else:
                out["status"] = "existing_match_no_question_codes"
    return {"mode":"offline_read_only", "generation_calls":0, "database_writes":0,
            "academic_saturation_claimed":False, "patterns":report}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--registry", type=Path, default=Path(__file__).with_name("registry.json"))
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    if args.output.resolve() in (args.input.resolve(), args.registry.resolve()):
        ap.error("Output must not overwrite inputs")
    data = json.loads(args.input.read_text(encoding="utf-8"))
    result = plan(json.loads(args.registry.read_text(encoding="utf-8")),
                  data["references"], data["patterns"], data["catalog_rows"])
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
        f.write("\n")

if __name__ == "__main__":
    main()
