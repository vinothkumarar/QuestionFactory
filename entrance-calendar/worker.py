"""Official-source monitor. Standard library only; no AI or paid APIs."""
import datetime as dt
import hashlib, json, os, re, sys
from html.parser import HTMLParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit, urlencode, urljoin

HOSTS = {'aeee.amrita.edu','amrita.edu','www.amrita.edu','bitsadmission.com','www.bitsadmission.com','admissions.bits-pilani.ac.in','jeemain.nta.nic.in','neet.nta.nic.in','nta.ac.in','www.nta.ac.in','viteee.vit.ac.in'}
FIELDS = ('registration_open','registration_close','exam_start','exam_end')
LABELS = {
'registration_open':r'(?:registration|application)(?: form)? (?:opens?|opening date|start date|starts?)',
'registration_close':r'(?:registration|application)(?: form)? (?:closes?|closing date|last date|deadline|end date)|last date (?:for|of) (?:online )?(?:application|registration)',
'exam_start':r'(?:exam(?:ination)?|test) (?:start date|starts?|begins?)',
'exam_end':r'(?:exam(?:ination)?|test) (?:end date|ends?|concludes?)'}
DATE = r'(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4})'
def allowed(url):
    p=urlsplit(url)
    return p.scheme=='https' and p.hostname in HOSTS and not p.username and not p.password and p.port in (None,443)
class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl): raise ValueError('Unapproved redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): raise ValueError("Database redirect refused")
class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.buf=[]; self.skip=0; self.title=[]; self.in_title=False; self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'): self.skip+=1
        if tag=='title': self.in_title=True
        if tag=='a':
            href=dict(attrs).get('href','')
            if href: self.links.append(href)
        if tag in ('tr','p','li','h1','h2','h3','div'): self.flush()
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'): self.skip=max(0,self.skip-1)
        if tag=='title': self.in_title=False
        if tag in ('tr','p','li','h1','h2','h3','div'): self.flush()
    def handle_data(self,s):
        if not self.skip:
            self.buf.append(s)
            if self.in_title: self.title.append(s)
    def flush(self):
        s=' '.join(' '.join(self.buf).split()); self.buf=[]
        if s: self.rows.append(s)
def parse_date(s):
    for f in ('%Y-%m-%d','%d %B %Y','%d %b %Y'):
        try: return dt.datetime.strptime(s,f).date().isoformat()
        except ValueError: pass
    raise ValueError('Invalid date')
def extract(html,year):
    p=Page(); p.feed(html); p.flush()
    values={f:set() for f in FIELDS}; evidence=[]; ambiguous=False
    # Require target year in title; don't infer date from unrelated years or vague rows.
    context=bool(re.search(r'\b'+str(year)+r'\b',' '.join(p.title)))
    # A single-year, non-session-specific explicit labelled date is the only automatic case.
    for row in p.rows:
        if len(row)>500: continue
        for field,label in LABELS.items():
            if not re.search(label,row,re.I): continue
            evidence.append(row[:300])
            m=re.fullmatch(r'\s*(?:'+label+r')\s*[:–—-]?\s*('+DATE+r')\s*',row,re.I)
            if not m or not context:
                ambiguous=True; continue
            try: d=parse_date(m[1])
            except ValueError: ambiguous=True; continue
            if int(d[:4]) not in (year-1,year) or (field.startswith('exam') and int(d[:4])!=year):
                ambiguous=True; continue
            values[field].add(d)
    if re.search(r'\b(?:tentative|session\s*[12i]|phase\s*[12i])\b',' '.join(p.rows),re.I):
        ambiguous=True
    if any(len(v)>1 for v in values.values()): ambiguous=True
    return {k:next(iter(v)) for k,v in values.items() if len(v)==1}, list(dict.fromkeys(evidence))[:20],ambiguous,p.links
def get(url):
    if not allowed(url): raise ValueError('Source host not approved')
    with build_opener(Redirect()).open(Request(url,headers={'User-Agent':'ExamHubCalendar/1.0','Accept':'text/html'}),timeout=20) as r:
        if not allowed(r.url) or r.headers.get_content_type()!='text/html': raise ValueError('Unsupported source type')
        raw=r.read(2_000_001)
        if len(raw)>2_000_000: raise ValueError('Source exceeds size limit')
        return raw.decode(r.headers.get_content_charset() or 'utf-8',errors='replace'),r.url,hashlib.sha256(raw).hexdigest()
def api(path,body=None):
    key=os.environ['SUPABASE_SERVICE_ROLE_KEY']; base=os.environ['SUPABASE_URL'].rstrip('/')
    if urlsplit(base).hostname!='phevtxnkwgcutokyujsi.supabase.co': raise ValueError('Unexpected database project')
    req=Request(base+'/rest/v1/'+path,data=json.dumps(body).encode() if body is not None else None,headers={'apikey':key,'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    with build_opener(NoRedirect()).open(req,timeout=25) as response: return json.load(response)
def classify(row,vals,ambiguous):
    if ambiguous or any(row.get(k) and row[k]!=v for k,v in vals.items()): return 'review',{}
    changes={k:v for k,v in vals.items() if not row.get(k)}
    merged={**row,**changes}
    for a,b in [('registration_open','registration_close'),('exam_start','exam_end')]:
        if merged.get(a) and merged.get(b) and merged[a]>merged[b]: return 'review',{}
    if changes:
        if any(row.get(k) and vals.get(k)!=row[k] for k in FIELDS): return 'review',{}
        return 'updated',changes
    existing={k:row[k] for k in FIELDS if row.get(k)}
    if existing and all(vals.get(k)==v for k,v in existing.items()): return 'verified',{}
    return 'review',{}
def main():
    config=api('entrance_calendar_settings?id=eq.1&select=paused')[0]
    if config['paused']: print('Calendar paused'); return
    rows=api('entrance_exam_calendar?select=*&is_published=eq.true&order=exam_code&limit=100')
    failures=0
    for row in rows:
        vals={}; evidence=[]; status='review'; changes={}; digest=None; source=row['source_url']; links=[]
        try:
            try: html,source,digest=get(source)
            except Exception:
                if source==row['official_url']: raise
                html,source,digest=get(row['official_url'])
            vals,evidence,ambiguous,urls=extract(html,row['exam_year'])
            links=list(dict.fromkeys(u for x in urls if (u:=urljoin(source,x)) and allowed(u) and re.search(r'notice|schedule|brochure|\.pdf',u,re.I)))[:15]
            status,changes=classify(row,vals,ambiguous)
        except Exception as e:
            status='error'; evidence=[type(e).__name__]; failures+=1
        result=api('rpc/calendar_record_check',{'p_id':row['id'],'p_expected':row['updated_at'],'p_status':status,'p_source':source,'p_hash':digest,'p_dates':changes,'p_candidate':vals,'p_evidence':evidence,'p_links':links})
        print(row['exam_code'],result)
    if failures: sys.exit(1)
if __name__=='__main__': main()
