"""Credit-free CIRE coverage diagnostics for AUTO runs.

A numeric-only sibling is a candidate catalog redundancy, not academic proof
of equivalence or a request to delete/mark an item saturated.
"""
from collections import Counter

from catalog_generator.catalog_selection import numeric_only_sibling

LEVELS = ("S1", "S2", "S3", "S4")


def explain_coverage(guidance, covered, progress=None, *, failed_ids=()):
    progress = progress or {}
    failed_ids = set(failed_ids)
    items = []
    counts = Counter()
    for p in guidance["possibilities"]:
        level = p.get("difficulty")
        if level not in LEVELS:
            continue
        pid = p.get("possibility_id")
        state = progress.get(pid, {})
        if covered.get(pid, 0):
            reason = "covered"
        elif (not pid or not p.get("qp_id") or not p.get("concept_id")
              or len(p.get("archetype_ids") or []) != 1
              or not (p.get("archetype_ids") or [None])[0]):
            reason = "catalog_structure_needs_review"
        elif state.get("coverage_status") == "review_required":
            reason = "review_required"
        elif int(state.get("pending_review_count") or 0):
            reason = "pending_candidate_review"
        elif numeric_only_sibling(p, guidance["possibilities"], covered):
            reason = "possible_equivalent_reasoning"
        elif pid in failed_ids:
            reason = "generation_failed_this_run"
        else:
            reason = "eligible"
        items.append({"possibility_id": pid, "difficulty": level, "reason": reason})
        counts[reason] += 1
    eligible = [x for x in items if x["reason"] == "eligible"]
    unresolved = [x for x in items if x["reason"] not in ("covered", "eligible")]
    no_eligible = not eligible
    if no_eligible and unresolved:
        message = ("NO ELIGIBLE NEW QUESTIONS. Do not retry AUTO Coverage unchanged. "
                   "Review flagged CIRE possibilities or pending candidates first; "
                   "equivalent-reasoning flags are provisional, not saturation.")
        status = "blocked_needs_catalog_or_candidate_review"
    elif no_eligible:
        message = ("NO ELIGIBLE NEW QUESTIONS. All available catalog possibilities are "
                   "already covered. Do not retry AUTO Coverage unchanged; "
                   "expand the CIRE catalog only for genuinely distinct reasoning.")
        status = "coverage_complete_not_saturated"
    else:
        message = f"{len(eligible)} eligible uncovered CIRE possibilities remain."
        status = "eligible_paths_available"
    return {
        "status": status,
        "message": message,
        "eligible_count": len(eligible),
        "counts_by_reason": dict(sorted(counts.items())),
        "possibility_details": items,
        "catalog_review_candidate_ids": [
            x["possibility_id"] for x in items
            if x["reason"] in ("possible_equivalent_reasoning", "catalog_structure_needs_review")
        ],
        "academic_saturation_claimed": False,
    }


def github_summary_lines(subtopic, requested, saved, diagnosis):
    return [
        f"## Question Factory AUTO Coverage — {subtopic}",
        "",
        f"**{diagnosis['message']}**",
        "",
        f"- Questions requested (maximum): {requested}",
        f"- New reasoning paths covered in this run: {saved}",
        f"- Uncovered eligible possibilities now: {diagnosis['eligible_count']}",
        f"- Catalog review candidates: {len(diagnosis['catalog_review_candidate_ids'])}",
        "",
        "| Reason | Possibilities |",
        "| --- | ---: |",
        *[f"| {reason.replace('_', ' ')} | {count} |"
          for reason, count in diagnosis["counts_by_reason"].items()],
        "",
        "Coverage completion or provisional equivalence is not proof of academic saturation.",
    ]
