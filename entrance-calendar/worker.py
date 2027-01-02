"""Official-source calendar monitor v1.1. Deterministic, no AI or paid APIs."""
import datetime as dt
import hashlib, json, os, re, sys, time, subprocess
from html.parser import HTMLParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlencode, urljoin
from tempfile import TemporaryDirectory
from pathlib import Path

VERSION = '1.1'
FIELDS = ('registration_open','registration_close','exam_start','exam_end')
PROFILES = {
    'AEEE': ({'aeee.amrita.edu','amrita.edu','www.amrita.edu'}, r'\b(?:AEEE|Amrita Entrance Examination)\b', ['https://www.amrita.edu/admissions/engineering/']),
    'BITSAT': ({'bitsadmission.com','www.bitsadmission.com','admissions.bits-pilani.ac.in'}, r'\bBITSAT\b', ['https://admissions.bits-pilani.ac.in/']),
    'JEE_MAIN': ({'jeemain.nta.nic.in','nta.ac.in','www.nta.ac.in'}, r'\bJEE\s*[- ]?\s*Main\b', []),
    'NEET_UG': ({'neet.nta.nic.in','nta.ac.in','www.nta.ac.in'}, r'\bNEET\b', []),
    'VITEEE': ({'viteee.vit.ac.in','vit.ac.in','www.vit.ac.in'}, r'\bVITEEE\b', ['https://vit.ac.in/vit-engineering-entrance-examination-viteee-2027-applications-open']),
}
HOSTS = set().union(*(p[0] for p in PROFILES.values()))
LABELS = {
    'registration_open':r'(?:registration|application)(?: form)? (?:opens?|opening date|start date|starts?)|(?:start|commencement|issue) of (?:online )?(?:registration|application(?: form)?)',
    'registration_close':r'(?:registration|application)(?: form)? (?:closes?|closing date|last date|deadline|end date)|last date (?:for|of) (?:submission of (?:the )?)?(?:online )?(?:application(?: form)?|registration|form)|deadline to apply(?: online)?',
    'exam_start':r'(?:exam(?:ination)?|test) (?:start date|starts?|begins?)',
    'exam_end':r'(?:exam(?:ination)?|test) (?:end date|ends?|concludes?)',
}
EXTRA = {
    'AEEE': {'registration_open':r'commencement of AEEE registration|applications for B\.Tech 20\d{2} opened on', 'registration_close':r'last date for AEEE registration'},
    'BITSAT': {'registration_open':r'start of BITSAT[- ]\d{4} application','registration_close':r'deadline to apply online for BITSAT[- ]\d{4}(?: for session[- ]1 or both the sessions)?'},
    'JEE_MAIN': {'registration_open':r'online submission of application form(?: starts?)?', 'registration_close':r'last date (?:for|of) (?:online )?submission of application form'},
    'NEET_UG': {'registration_open':r'online submission of application form(?: starts?)?', 'registration_close':r'last date (?:for|of) (?:online )?submission of application form'},
    'VITEEE': {'registration_open':r'issue of online application','registration_close':r'last date for submission of online form|last date for online application'},
}
MONTH = r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
DAY = r'\d{1,2}(?:st|nd|rd|th)?'
DATE = rf'(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{4}}|{DAY}[\s-]+{MONTH}[,\s-]+\d{{4}}|{MONTH}\s+{DAY}[,\s]+\d{{4}})'
QUAL = r'\b(?:tentativ\w*|provisional|session\s*[-–]?\s*(?:[12]|i{1,2})\b|phase\s*[-–]?\s*(?:[12]|i{1,2})\b)'
SEPARATOR = r'\s*[:–—-]?\s*'
MAX_BYTES = 8_000_000

def allowed(url, code=None):
    try:
        p=urlsplit(url)
        hosts=PROFILES[code][0] if code in PROFILES else HOSTS
        return p.scheme=='https' and p.hostname in hosts and not p.username and not p.password and p.port in (None,443)
    except ValueError: return False

class Redirect(HTTPRedirectHandler):
    def __init__(self,code): self.code=code
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl,self.code): raise ValueError('Unapproved redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): raise ValueError('Database redirect refused')

class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.buf=[]; self.skip=0; self.title=[]; self.in_title=False; self.links=[]; self.anchor=None; self.anchor_text=[]; self.in_row=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'): self.skip+=1
        if tag=='title': self.in_title=True
        if tag=='a':
            self.anchor=dict(attrs).get('href'); self.anchor_text=[]
        if tag=='tr': self.flush(); self.in_row+=1
        if not self.in_row and tag in ('p','li','h1','h2','h3','h4','h5','h6','div','dt','dd'): self.flush()
        if tag in ('td','th','br'): self.buf.append(' ')
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'): self.skip=max(0,self.skip-1)
        if tag=='title': self.in_title=False; self.flush()
        if tag=='a' and self.anchor:
            self.links.append((self.anchor,' '.join(self.anchor_text))); self.anchor=None
        if tag=='tr': self.in_row=max(0,self.in_row-1); self.flush()
        if not self.in_row and tag in ('p','li','h1','h2','h3','h4','h5','h6','div','dt','dd'): self.flush()
    def handle_data(self,s):
        if not self.skip:
            self.buf.append(s)
            if self.in_title: self.title.append(s)
            if self.anchor: self.anchor_text.append(s)
    def flush(self):
        s=' '.join(''.join(self.buf).split()); self.buf=[]
        if s: self.rows.append(s)
def page_parse(html):
    p=Page(); p.feed(html); p.close(); p.flush(); return p

def parse_date(s):
    s=re.sub(r'(?<=\d)(st|nd|rd|th)\b','',s,flags=re.I)
    s=re.sub(r'[,\s]+',' ',s).strip()
    if re.search('[a-z]',s,re.I): s=s.replace('-',' ')
    else: s=s.replace('.','/').replace('-','/') if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',s) else s
    for f in ('%Y-%m-%d','%d %B %Y','%d %b %Y','%B %d %Y','%b %d %Y','%d/%m/%Y'):
        try: return dt.datetime.strptime(s,f).date().isoformat()
        except ValueError: pass
    raise ValueError('Invalid date')

def extract_rows(rows, title, year, code=None):
    values={f:set() for f in FIELDS}; evidence=[]; ambiguous=False
    profile=PROFILES.get(code)
    head=' '.join([title]+rows[:25])
    year_pattern=r'\b'+str(year)+r'\b'
    wrong_title=bool(re.search(r'\b20\d{2}\b',title)) and not re.search(year_pattern,title)
    context=not wrong_title and bool(re.search(year_pattern,title if not profile else head)) and (not profile or bool(re.search(profile[1],head,re.I)))
    # Never auto-apply session-specific/tentative schedules. Keep extracted candidates for review.
    qualified=bool(re.search(QUAL,' '.join(rows),re.I))
    labels={k:label+('|' + EXTRA[code][k] if code in EXTRA and k in EXTRA[code] else '') for k,label in LABELS.items()}
    for i,row in enumerate(rows):
        if len(row)>500: continue
        for field,label in labels.items():
            if not re.search(label,row,re.I): continue
            candidates=[row]
            # Join only a date-only neighbouring block, never another semantic label.
            if re.fullmatch(r'(?:'+label+r')\s*[:–—-]?',row,re.I):
                for j in ((i-1,) if code in ('VITEEE','BITSAT') and i>0 and re.fullmatch(DATE,rows[i-1],re.I) else (i+1,)):
                    if 0<=j<len(rows) and re.fullmatch(DATE,rows[j],re.I):
                        candidates.append(row+' '+rows[j])
            found=set()
            for candidate in candidates:
                m=re.fullmatch(r'(?:'+label+r')'+SEPARATOR+r'('+DATE+r')\.?',candidate,re.I)
                if not m: m=re.fullmatch(r'('+DATE+r')'+SEPARATOR+r'(?:'+label+r')',candidate,re.I)
                if not m: continue
                try: d=parse_date(m[1])
                except ValueError: continue
                if int(d[:4]) not in (year-1,year) or (field.startswith('exam') and int(d[:4])!=year): continue
                found.add(d); evidence.append(candidate[:300])
            if not found or not context:
                ambiguous=True; evidence.append('Unresolved: '+row[:260]); continue
            values[field].update(found)
    if code=='AEEE' and context:
        for row in rows:
            m=re.fullmatch(r'AEEE\s+'+str(year)+rf' will be conducted between ({MONTH}\s+{DAY}) and ({MONTH}\s+{DAY})\s+({year})\.?',row,re.I)
            if m:
                try:
                    values['exam_start'].add(parse_date(m[1]+' '+m[3]))
                    values['exam_end'].add(parse_date(m[2]+' '+m[3]))
                    evidence.append(row)
                except ValueError: ambiguous=True
    if qualified: ambiguous=True; evidence.append('Session-specific or tentative content: manual review required')
    if not context: ambiguous=True; evidence.append('Exam/year context not established')
    if any(len(v)>1 for v in values.values()): ambiguous=True; evidence.append('Conflicting dates')
    return {k:next(iter(v)) for k,v in values.items() if len(v)==1},list(dict.fromkeys(evidence))[:20],ambiguous

def extract(html,year,code=None):
    p=page_parse(html)
    vals,evidence,ambiguous=extract_rows(p.rows,' '.join(p.title),year,code)
    return vals,evidence,ambiguous,[u for u,_ in p.links]

def get(url,code=None):
    if not allowed(url,code): raise ValueError('Source host not approved')
    errors=[]
    for attempt in range(2):
        try:
            with build_opener(Redirect(code)).open(Request(url,headers={'User-Agent':'ExamHubCalendar/1.1','Accept':'text/html,application/pdf'}),timeout=8) as r:
                if not allowed(r.url,code): raise ValueError('Unapproved final URL')
                raw=r.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES: raise ValueError('Source exceeds size limit')
                kind=r.headers.get_content_type()
                if raw.startswith(b'%PDF-'): kind='application/pdf'
                if kind not in ('text/html','application/pdf'): raise ValueError('Unsupported source type: '+kind)
                return raw,r.url,kind,r.headers.get_content_charset() or 'utf-8'
        except HTTPError as e:
            errors.append('HTTP '+str(e.code))
            if e.code not in (408,429,500,502,503,504): break
        except (URLError,TimeoutError,OSError) as e: errors.append(type(e).__name__+': '+str(e)[:180])
        except ValueError: raise
        if attempt==0: time.sleep(1)
    raise ValueError(' / '.join(errors))

def pdf_rows(raw):
    with TemporaryDirectory() as folder:
        src=Path(folder)/'notice.pdf'; src.write_bytes(raw)
        result=subprocess.run(['pdftotext','-layout','-f','1','-l','15',str(src),'-'],capture_output=True,check=True,timeout=15)
        rows=[' '.join(x.split()) for x in result.stdout.decode('utf-8','replace').splitlines() if x.strip()]
        if not rows: raise ValueError('PDF has no extractable text; scanned notice requires review')
        return rows

def notice_links(p,source,row):
    year=str(row['exam_year']); code=row['exam_code']; profile=PROFILES.get(code)
    found=[]
    for href,label in p.links:
        url=urljoin(source,href); text=href+' '+label
        if not allowed(url,code) or not re.search(r'\.pdf(?:[?#]|$)|notice|schedule|brochure|prospectus|information bulletin|important dates',text,re.I): continue
        if not re.search(r'\b'+year+r'\b',text) or (profile and not re.search(profile[1],text,re.I)): continue
        if url!=source and url not in found: found.append(url)
    return found[:3]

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

def inspect(row,previous=None):
    code=row['exam_code']; year=row['exam_year']; source=row['source_url']; failures=[]; links=[]; documents=[]
    alternatives=PROFILES.get(code,(None,None,[]))[2]
    for url in dict.fromkeys([source,row['official_url']]+[u for u in alternatives if not re.search(r'20\d{2}',u) or str(year) in u]):
        try:
            raw,source,kind,charset=get(url,code); documents.append((raw,source,kind,charset)); break
        except Exception as e: failures.append(f'{url}: {type(e).__name__}: {str(e)[:250]}')
    if not documents: return 'error',{},None,source,{},failures,[]
    notice_failed=False
    for url in alternatives[:1]:
        if url not in {d[1] for d in documents} and (not re.search(r'20\d{2}',url) or str(year) in url):
            try: documents.append(get(url,code))
            except Exception as e: failures.append(f'{url}: {type(e).__name__}: {str(e)[:250]}')
    # Up to three eligible notices including one hop through a notice-detail HTML page.
    for b,u,k,c in documents:
        if k!='text/html': continue
        for url in notice_links(page_parse(b.decode(c,errors='replace')),u,row):
            if len(links)>=3: break
            if url in links or url in {d[1] for d in documents}: continue
            links.append(url)
            try: documents.append(get(url,code))
            except Exception as e:
                notice_failed=True; failures.append(f'{url}: {type(e).__name__}: {str(e)[:250]}')
    # Include child notices in fingerprint, so a PDF changed at the same URL is processed.
    digest=hashlib.sha256(json.dumps([(u,hashlib.sha256(b).hexdigest()) for b,u,_,_ in documents],sort_keys=True).encode()).hexdigest()
    marker_prefix='extractor '+VERSION+' ambiguous='
    if previous and previous.get('source_hash')==digest and not failures:
        markers=[x for x in previous.get('evidence',[]) if isinstance(x,str) and x.startswith(marker_prefix)]
        if markers and not any('Extraction failed:' in str(x) for x in previous.get('evidence',[])) and previous.get('status') in ('updated','verified','review'):
            vals=previous.get('candidate') or {}; ambiguous=markers[0].endswith('true')
            status,changes=classify(row,vals,ambiguous)
            return status,changes,digest,source,vals,previous['evidence'],links
    all_vals={}; evidence=list(failures); ambiguous=False; conflict=set()
    for b,u,k,c in documents:
        try:
            if k=='application/pdf': v,e,a=extract_rows(pdf_rows(b),'',year,code)
            else: v,e,a,_=extract(b.decode(c,errors='replace'),year,code)
            evidence.extend([u+': '+s for s in e])
            ambiguous |= a
            for field,value in v.items():
                if field in all_vals and all_vals[field]!=value: conflict.add(field)
                all_vals[field]=value
            if not v and k=='application/pdf': ambiguous=True
        except Exception as e:
            ambiguous=True; evidence.append(f'Extraction failed: {u}: {type(e).__name__}: {str(e)[:250]}')
    for field in conflict: all_vals.pop(field,None)
    ambiguous |= bool(conflict or notice_failed)
    if conflict: evidence.append('Conflicting sources: '+', '.join(sorted(conflict)))
    if not all_vals: evidence.append('No explicit exam-specific dates found; retained current dates')
    evidence=[marker_prefix+str(ambiguous).lower()]+evidence[:29]
    status,changes=classify(row,all_vals,ambiguous)
    return status,changes,digest,source,all_vals,evidence,links

def main():
    config=api('entrance_calendar_settings?id=eq.1&select=paused')[0]
    if config['paused']: print('Calendar paused'); return
    rows=api('entrance_exam_calendar?select=*&is_published=eq.true&order=exam_code&limit=100')
    failures=0
    for row in rows:
        try:
            # A cache failure cannot prevent checking the exam.
            previous=None
            try:
                history=api('entrance_calendar_checks?'+urlencode({'exam_id':'eq.'+row['id'],'select':'status,source_hash,candidate,evidence','order':'checked_at.desc,id.desc','limit':1}))
                previous=history[0] if history else None
            except Exception as e: print(row['exam_code'],'cache unavailable',type(e).__name__)
            status,changes,digest,source,vals,evidence,links=inspect(row,previous)
        except Exception as e:
            status,changes,digest,source,vals,evidence,links='error',{},None,row['source_url'],{},[f'{type(e).__name__}: {str(e)[:250]}'],[]
        if status=='error': failures+=1
        try:
            result=api('rpc/calendar_record_check',{'p_id':row['id'],'p_expected':row['updated_at'],'p_status':status,'p_source':source,'p_hash':digest,'p_dates':changes,'p_candidate':vals,'p_evidence':evidence,'p_links':links})
            print(row['exam_code'],result)
        except Exception as e:
            failures+=1; print(row['exam_code'],'history write failed:',type(e).__name__,file=sys.stderr)
    if failures: sys.exit(1)
if __name__=='__main__': main()
