"""Render a private EIB admin report from existing offline checkpoints."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

def make_report(index, observations, checkpoint, intents=None):
    if any(x.get("schema_version")!=1 for x in (index,observations,checkpoint)):
        raise ValueError("Invalid source or checkpoint schema")
    refs=[]
    for r in index["records"]:
        refs.append({k:r.get(k) for k in ("id","exam","year","paper","date","shift","archive_url",
                    "listing_status","document_status","permission_status","document_url")})
    watches=[]
    for e in checkpoint["entries"]:
        watches.append({k:e.get(k) for k in ("code","tracks","catalog_state","next_action","reference_clearance_required","change")})
    obs=[]
    for o in observations.get("observations",[]):
        obs.append({k:o.get(k) for k in ("locator","abstract_skill","candidate_subtopic","state")})
    intents=intents or {"targets":[]}
    return {"schema_version":1,"report_type":"eib_admin_read_only","prepared_at":datetime.now(timezone.utc).isoformat(),
            "source_note":"Saved checkpoint and archive listings; not live dashboard data.",
            "references":refs,"pending_discovery":index.get("pending_discovery",[]),"observations":obs,
            "observation_reference":observations.get("reference",{}).get("document_id"),
            "watchlist":watches,"intents":[{k:t.get(k) for k in ("target_id","subtopic_code","possibility_id","state")} for t in intents.get("targets",[])],
            "generation_calls":0,"database_writes":0,"dispatch_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    base=Path(__file__).parent
    p.add_argument("--index",type=Path,default=base/"reference_index.json")
    p.add_argument("--observations",type=Path,default=base/"reference_observations.json")
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--intents",type=Path)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if a.output.resolve() in {x.resolve() for x in (a.index,a.observations,a.checkpoint,a.intents) if x}:
        p.error("Output must not overwrite inputs")
    read=lambda x:json.loads(x.read_text(encoding="utf-8"))
    r=make_report(read(a.index),read(a.observations),read(a.checkpoint),read(a.intents) if a.intents else None)
    with a.output.open("x",encoding="utf-8") as f: json.dump(r,f,indent=2);f.write("\n")
if __name__=="__main__":main()
