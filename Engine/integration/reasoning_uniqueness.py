"""Subtopic-scoped reasoning uniqueness screening.

The caller supplies ONLY questions from the canonical Master subtopic.
Every candidate is checked against its batch and the complete supplied bank.
"""
import json
import re


def question_skeleton(value):
    """Normalize harmless typography while preserving all substantive numbers.

    Numeric values are part of a question's identity. Erasing them caused
    legitimate numerical practice variants to be rejected deterministically.
    """
    value = str(value).casefold()
    value = re.sub(r"[^\\w\\d]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def find_reasoning_duplicates(client, candidates, existing, model="gpt-5", chunk_size=40):
    """Return rejected candidate indexes, keeping earlier candidate on ties."""
    if not 1 <= chunk_size <= 100:
        raise ValueError("Invalid chunk size")
    new = [{"id": "new_" + str(i), "question": q["question_text"]} for i,q in enumerate(candidates)]
    old = [{"id": "existing_" + str(i), "question": q["question_text"]} for i,q in enumerate(existing)]
    rejected = set()
    reasons = []
    reason_by_index = {}
    seen = {}
    for row in old + new:
        key = question_skeleton(row["question"])
        if not key:
            raise RuntimeError("Empty normalized question")
        if key in seen and row["id"].startswith("new_"):
            rejected.add(int(row["id"].split("_")[1]))
            reason="Identical normalized full question (numbers preserved): " + row["id"] + " vs " + seen[key]
            reasons.append(reason)
            reason_by_index.setdefault(int(row["id"].split("_")[1]),reason)
        else:
            seen.setdefault(key, row["id"])
    instructions = (
        "Review exam-question duplication within one Master subtopic. Compare NEW to EXISTING "
        "and NEW to NEW. A shared equation, concept or broad pattern is NOT sufficient to reject. "
        "Reject exact or near-exact copies keeping substantive givens, unknown and answer, "
        "even if names, settings or wording changed. Numerical parameters are substantive "
        "givens: changed numerical inputs and a genuinely recalculated correct answer "
        "can be a useful practice variant even with the same formula or reasoning. "
        "Do not reject solely for using the same law, same category, or numerical "
        "method. But changing only units, prose, names or location without changing "
        "the underlying calculation and answer is a superficial copy. Evaluate actual "
        "numbers, requested unknown, function parameters, solution and answer; "
        "verify academic correctness separately. "
        "When uncertain, do not label it a confirmed duplicate; downstream correctness "
        "and catalog-relevance validators remain mandatory. "
        "Return ONLY JSON object with 'duplicates': array of objects with string "
        "'new_id', 'matches_id', 'reason'. Each pair must involve a new question."
    )
    chunks = [old[i:i+chunk_size] for i in range(0,len(old),chunk_size)] or [[]]
    # Review against all existing questions and all candidate peers; do not
    # depend on the order in which model reports equivalent pairs.
    pairs = []
    for chunk in chunks:
        corpus = chunk + new
        response = client.responses.create(
            model=model, input=instructions+"\n"+json.dumps(corpus,ensure_ascii=False)+"\nReturn only JSON.")
        raw = response.output_text.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
        payload = json.loads(raw)
        if not isinstance(payload,dict) or not isinstance(payload.get("duplicates"),list):
            raise RuntimeError("Malformed uniqueness review")
        ids = {r["id"] for r in corpus}
        for pair in payload["duplicates"]:
            if not isinstance(pair,dict) or any(not isinstance(pair.get(k),str) or not pair[k].strip()
                for k in ("new_id","matches_id","reason")):
                raise RuntimeError("Malformed uniqueness match")
            x,y = pair["new_id"],pair["matches_id"]
            if x not in ids or y not in ids or not x.startswith("new_") or x==y:
                raise RuntimeError("Invalid uniqueness match IDs")
            pairs.append((x,y,pair["reason"]))
    # An existing match always disqualifies a new candidate. Within new
    # candidates, retain the earliest viable candidate in each duplicate pair.
    for x,y,reason in pairs:
        if y.startswith("existing_"):
            rejected.add(int(x.split("_")[1]))
            reasons.append(reason)
            reason_by_index.setdefault(int(x.split("_")[1]),reason)
    for x,y,reason in pairs:
        if y.startswith("new_"):
            ix,iy = int(x.split("_")[1]),int(y.split("_")[1])
            if ix not in rejected and iy not in rejected:
                rejected.add(max(ix,iy))
                reasons.append(reason)
                reason_by_index.setdefault(max(ix,iy),reason)
    return {"rejected_indices":sorted(rejected),"reasons":reasons[:30],
            "reason_by_index":{str(i):reason_by_index.get(i,"Reasoning-equivalent question") for i in sorted(rejected)},
            "reviewed":len(new),"existing_count":len(old),"chunks_reviewed":len(chunks)}


def review_reasoning_uniqueness(client, candidates, existing, model="gpt-5", chunk_size=40):
    result = find_reasoning_duplicates(client,candidates,existing,model,chunk_size)
    if result["rejected_indices"]:
        raise RuntimeError("Reasoning-equivalent questions rejected: "+json.dumps(result))
    return {"status":"passed","new_count":len(candidates),
            "existing_count":len(existing),"chunks_reviewed":result["chunks_reviewed"]}
