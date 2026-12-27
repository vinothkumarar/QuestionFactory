"""Verified, original diagrams for existing CIRE paths. No model-generated assets.

Only registered templates with matching saved academic content are callable.
Existing Biology upload and review behavior is kept intact. Other subjects use
content-addressed PNGs and the service-role-only atomic visual save RPC.
"""
import base64
import hashlib
import urllib.error
from copy import deepcopy
from Engine.integration import biology_visual_templates as bio
from Engine.integration.visual_template_assets import TEMPLATES as ORIGINAL_TEMPLATES
from Engine.integration.biology_neet_visual_assets import NEET_VISUALS
TEMPLATES={**ORIGINAL_TEMPLATES,**NEET_VISUALS}

BUCKET=bio.BUCKET
validate_bucket=bio.validate_bucket

def registered(target):
    return target.get("possibility_id") in TEMPLATES or target.get("possibility_id")==bio.TARGET

def candidate(target,subject):
    pid=target.get("possibility_id")
    subject=subject.strip().casefold()
    if pid==bio.TARGET:
        if subject!="biology": raise ValueError("Visual template subject mismatch")
        return bio.candidate(target)
    if pid not in TEMPLATES: return None
    e=TEMPLATES[pid]
    if subject!=e["subject"] or target.get("difficulty")!=e["level"] or any(target.get(k)!=e[v] for k,v in (("givens","givens"),("unknown","unknown"),("reasoning_steps","steps"))):
        raise ValueError("Registered visual target content changed; revalidate template before generation")
    if len(target.get("archetype_ids",[]))!=1:
        raise ValueError("Visual template requires one existing CIRE archetype")
    opts=e["options"]
    return dict(question_text=e["question"],**{"option_"+k:v for k,v in zip("abcd",opts)},
        correct_option="ABCD"[e["correct"]],answer=opts[e["correct"]],explanation=e["explanation"],
        concept_tested=e["concept"],concept_definition=e["definition"],question_pattern=e["pattern"],
        question_archetype=e["archetype"],possibility_givens=e["transcript"],
        possibility_unknown=e["unknown"],possibility_reasoning_steps="; ".join(e["steps"]),
        catalog_concept_id=target["concept_id"],catalog_qp_id=target["qp_id"],
        catalog_archetype_id=target["archetype_ids"][0],catalog_possibility_id=pid,_visual_template=pid)

def marker(q):
    return q.get("_visual_template") or q.get("_biology_visual")

def review_payload(q):
    pid=marker(q)
    if pid==bio.TARGET: return bio.review_payload(q)
    if not pid: return q
    result=deepcopy(q)
    result["question_text"]+="\n[Attached original visual; complete deterministic transcription for independent review: "+TEMPLATES[pid]["transcript"]+"]"
    return result

def upload(base,key,pid):
    if pid==bio.TARGET: return bio.upload(base,key)
    e=TEMPLATES[pid]
    data=base64.b64decode(e["png"],validate=True)
    if len(data)>1048576 or data[:8]!=b"\x89PNG\r\n\x1a\n" or hashlib.sha256(data).hexdigest()!=e["sha256"]:
        raise RuntimeError("Verified diagram checksum or format failed")
    validate_bucket(base,key)
    path="/storage/v1/object/"+BUCKET+"/"+e["path"]
    try:
        bio._request(base,key,path,"POST",data,{"Content-Type":"image/png","x-upsert":"false"})
    except urllib.error.HTTPError as exc:
        if exc.code not in (400,409): raise
    public_path="/storage/v1/object/public/"+BUCKET+"/"+e["path"]
    returned=bio._request(base,key,public_path,auth=False)
    if hashlib.sha256(returned).hexdigest()!=e["sha256"]:
        raise RuntimeError("Public visual checksum mismatch")
    return base+public_path

def save_rpc(pid):
    return "rpc/save_biology_visual_question_atomic" if pid==bio.TARGET else "rpc/save_registered_visual_question_atomic"

