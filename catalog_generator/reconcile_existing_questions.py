"""Idempotent legacy question → saved CIRE possibility reconciliation.

All writes are to the private question_cire_reconciliation table. Existing
questions, question_catalog_provenance, and CIRE catalogs are never modified.
This is a bounded, auditable workflow. AI uncertainty leaves a question unmatched.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter
from openai import OpenAI
from catalog_generator.catalog_reader import load_active_catalog

DIFFICULTIES = {"S1", "S2", "S3", "S4"}

def request(table, params=None, method="GET", payload=None, prefer=None):
    base=os.environ["SUPABASE_URL"].rstrip("/")
    token=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    url=base+"/rest/v1/"+table
    if params: url+="?"+urllib.parse.urlencode(params)
    headers={"apikey":token,"Authorization":"Bearer "+token,"Content-Type":"application/json"}
    if prefer: headers["Prefer"]=prefer
    req=urllib.request.Request(url,headers=headers,method=method,
        data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode())
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            return json.loads(response.read() or b"[]")
    except Exception as e:
        raise RuntimeError("Reconciliation DB "+table.split("?")[0]+": "+str(e)[:220]) from e

def possibilities(catalog):
    result=[]
    for concept in catalog.get("concepts",[]):
        for qp in concept.get("patterns",[]):
            archetypes=qp.get("archetypes",[])
            if len(archetypes)!=1: continue
            for pos in qp.get("possibilities",[]):
                if str(pos.get("status","generated")).lower() in {
                    "redundant","needs_correction","invalid","rejected","blocked","saturated","disabled","quarantined"}:
                    continue
                if pos.get("difficulty") not in DIFFICULTIES: continue
                result.append({
                    "concept_id":concept.get("id"),"concept":concept.get("name"),
                    "qp_id":qp.get("id"),"pattern":qp.get("description"),
                    "archetype_id":archetypes[0].get("id"),"archetype":archetypes[0].get("name"),
                    "possibility_id":pos.get("id"),"difficulty":pos.get("difficulty"),
                    "givens":pos.get("givens"),"unknown":pos.get("unknown"),
                    "reasoning_steps":pos.get("reasoning_steps")})
    return [p for p in result if all(p.get(k) for k in
        ("concept_id","qp_id","archetype_id","possibility_id"))]

def reconcile(code, maximum=25):
    if not re.fullmatch(r"[A-Z0-9_]{3,80}",code): raise ValueError("Invalid Master subtopic")
    if not 1<=maximum<=100: raise ValueError("Maximum must be 1-100")
    st=request("subtopics",{"code":"eq."+code,"select":"id,subtopic_name"})
    if len(st)!=1: raise RuntimeError("Master subtopic not found")
    row=request("question_cire_catalog",{"subtopic_code":"eq."+code,"select":"synced_at"})
    if len(row)!=1: raise RuntimeError("Saved CIRE catalog not found")
    stamp=row[0]["synced_at"]
    paths=possibilities(load_active_catalog(code)["catalog"])
    if not paths: raise RuntimeError("No eligible CIRE possibilities")
    # Provenance-mapped questions are already authoritative and require no AI review.
    provenance=set()
    for offset in range(0,100000,1000):
        batch=request("question_catalog_provenance",{"subtopic_code":"eq."+code,"select":"question_id","limit":1000,"offset":offset})
        provenance.update(r["question_id"] for r in batch)
        if len(batch)<1000: break
    else: raise RuntimeError("Too many provenance rows")
    old=[]
    for offset in range(0,100000,1000):
        batch=request("questions",{"subtopic_id":"eq."+st[0]["id"],
            "select":"id,question_text,option_a,option_b,option_c,option_d,answer,explanation,difficulty,concept_tested,question_archetype",
            "order":"id.asc","limit":1000,"offset":offset})
        old.extend(batch)
        if len(batch)<1000: break
    else: raise RuntimeError("Too many questions")
    cached={}
    for offset in range(0,100000,1000):
        batch=request("question_cire_reconciliation",{"subtopic_code":"eq."+code,
            "select":"question_id,catalog_synced_at,status","limit":1000,"offset":offset})
        for r in batch: cached[r["question_id"]]=r
        if len(batch)<1000: break
    else: raise RuntimeError("Too many reconciliation rows")
    pending=[q for q in old if q["id"] not in provenance
             and not(q["id"] in cached and cached[q["id"]]["catalog_synced_at"]==stamp)]
    pending=pending[:maximum]
    stats=Counter()
    client=OpenAI(api_key=os.environ["OPENAI_API_KEY"]) if pending else None
    for q in pending:
        # Include all eligible paths to avoid prematurely assigning to a poor local match.
        prompt=("You are an independent academic question-to-CIRE matcher. "
            "Decide whether the complete mathematical reasoning of ONE EXISTING MCQ matches "
            "EXACTLY ONE of these existing subtopic CIRE possibilities. "
            "Not merely the same topic or notation. If none, uncertain, or solution appears "
            "mathematically incorrect, return unmatched or uncertain. "
            "Never invent an ID. Preserve the question; this is metadata analysis only. "
            "Return ONLY JSON object with keys status ('matched','unmatched','uncertain'), "
            "possibility_id (string or null), reason (concrete short explanation).")
        payload={"subtopic_code":code,"subtopic":st[0]["subtopic_name"],
            "question":{k:v for k,v in q.items() if k!="id"},"eligible_possibilities":paths}
        result=client.responses.create(model=(os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL","gpt-6.1-sol")),
            input=prompt+"\n"+json.dumps(payload,ensure_ascii=False)+"\nReturn JSON only.")
        raw=result.output_text.strip()
        if raw.startswith("```"):raw=re.sub(r"^```(?:json)?\s*|\s*```$","",raw)
        data=json.loads(raw)
        status=data.get("status")
        pid=data.get("possibility_id")
        reason=str(data.get("reason") or "").strip()[:1400]
        match=next((v for v in paths if v["possibility_id"]==pid),None)
        if status not in {"matched","unmatched","uncertain"} or not reason:
            raise RuntimeError("Malformed CIRE matching output; question preserved")
        if status=="matched" and match is None:
            status="uncertain";reason="AI selected nonexistent CIRE possibility; "+reason
        if status!="matched":match=None
        record={"question_id":q["id"],"subtopic_code":code,
            "catalog_synced_at":stamp,"status":status,"reason":reason,
            "concept_id":match["concept_id"] if match else None,
            "qp_id":match["qp_id"] if match else None,
            "archetype_id":match["archetype_id"] if match else None,
            "possibility_id":match["possibility_id"] if match else None,
            "review":{"method":"independent_reasoning_alignment",
                      "model":(os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL","gpt-6.1-sol")),"academic_certified":False}}
        request("question_cire_reconciliation",{"on_conflict":"question_id"},method="POST",
            payload=record,prefer="resolution=merge-duplicates,return=representation")
        stats[status]+=1
        print(json.dumps({"question_id":q["id"],"status":status,
            "possibility_id":record["possibility_id"],"reason":reason},ensure_ascii=False),flush=True)
    # Recompute from DB; never use optimistic local totals to claim full coverage.
    remaining=max(0,len([q for q in old if q["id"] not in provenance])-
        len([q for q in old if q["id"] not in provenance and
            (q["id"] in cached and cached[q["id"]]["catalog_synced_at"]==stamp)])-
        sum(stats.values()))
    summary={"subtopic_code":code,"existing_questions":len(old),"provenance":len(provenance),
        "processed":sum(stats.values()),"matched":stats["matched"],
        "unmatched":stats["unmatched"],"uncertain":stats["uncertain"],
        "remaining_to_reconcile":remaining,"catalog_synced_at":stamp}
    from pathlib import Path
    Path("cire_reconciliation_report.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"reconciliation_summary":summary}),flush=True)
    return summary

def main():
    code=os.environ.get("MASTER_SUBTOPIC_CODE","").strip().upper()
    max_items=int(os.environ.get("RECONCILE_MAX_QUESTIONS","25"))
    reconcile(code,max_items)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("CIRE RECONCILIATION FAILED: "+str(exc),file=sys.stderr,flush=True)
        sys.exit(1)
