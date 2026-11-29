"""Sync CIRE catalog JSON files to Supabase after generation or on demand."""
import json, os, pathlib, urllib.request, urllib.error
root=pathlib.Path("Engine/catalog/cire/master")
url=os.environ["SUPABASE_URL"].rstrip("/")+"/rest/v1/question_cire_catalog?on_conflict=subtopic_code"
key=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
files=sorted(root.glob("*.json"))
print(f"CIRE files found: {len(files)}")
done=0; failed=[]
for f in files:
 try:
  d=json.loads(f.read_text(encoding="utf-8"))
  code=d.get("subtopic")
  if not code or not isinstance(d.get("concepts"),list): raise ValueError("missing subtopic or concepts")
  concepts=d["concepts"]
  patterns=[p for c in concepts for p in c.get("patterns",[])]
  row={"subtopic_code":code,"catalog":d,"concept_count":len(concepts),"qp_count":len(patterns),"archetype_count":sum(len(p.get("archetypes",[])) for p in patterns),"possibility_count":sum(len(p.get("possibilities",[])) for p in patterns),"source_path":str(f)}
  req=urllib.request.Request(url,data=json.dumps(row).encode(),method="POST",headers={"apikey":key,"Authorization":"Bearer "+key,"Content-Type":"application/json","Prefer":"resolution=merge-duplicates,return=minimal"})
  with urllib.request.urlopen(req,timeout=30) as response: response.read()
  done+=1
 except Exception as e: failed.append(f"{f.name}: {e}")
print(f"CIRE sync: {done} synced, {len(failed)} failed")
for e in failed[:30]: print("ERROR",e)
if failed: raise SystemExit(1)
