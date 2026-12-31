import time,re,os,json,hashlib,threading,requests,bs4,fitz,sys,datetime as dt,concurrent.futures as cf,unicodedata
from urllib.parse import urlsplit,urljoin,urldefrag
from urllib.robotparser import RobotFileParser
from pathlib import Path as P
from collections import defaultdict

routes=json.loads(P('routes.json').read_text('utf8'))
root=P('state');root.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_text('utf8')) if p.exists() else {}
def put(p,x):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix('.tmp');t.write_text(json.dumps(x,ensure_ascii=False,indent=1),'utf8');os.replace(t,p)
def sha(b):return hashlib.sha256(b).hexdigest()
def key(u):return sha(u.encode())
def now():return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
def path(u):return root/(key(u)+'.json')
sources=defaultdict(list)
for i,r in routes.items():
 for u in r['sources']:sources[u].append(i)
host=lambda u:urlsplit(u).hostname
approved={host(u) for u in sources}
def allowed(u,origin):
 z=urlsplit(u)
 return z.scheme in ('http','https') and not z.username and z.port in (None,80,443) and z.hostname and (z.hostname in approved or z.hostname.endswith('.ac.jp') and z.hostname.split('.')[-3:]==host(origin).split('.')[-3:])
from email.utils import parsedate_to_datetime
from math import ceil
PERIOD=180*60
BOOK=P('backoff.json')
guard=threading.RLock()
locks=defaultdict(threading.Lock)
rule_locks=defaultdict(threading.Lock)
last={};bots={};pauses={};healthy=set()
trace=threading.local()

class Paused(Exception):pass

def domain(url):
 return key(host(url).rstrip('.').encode('idna').decode('ascii').lower())

def stamp(value):
 try:return dt.datetime.fromtimestamp(value,dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
 except (OSError,OverflowError,ValueError):return '超出日期范围，保持暂停'

def retry_time(value,clock):
 text=(value or '').strip()
 try:
  if re.fullmatch('[0-9]+',text):
   text=text.lstrip('0') or '0'
   return ceil(clock)+int(text) if len(text)<100 else 10**100
  when=parsedate_to_datetime(text)
  if not when.tzinfo:when=when.replace(tzinfo=dt.timezone.utc)
  return ceil(when.timestamp())
 except (TypeError,ValueError,OverflowError):return 0

def active(keys):
 with guard:
  entry=max((pauses.get(k,{}) for k in keys),key=lambda e:e.get('until',0),default={})
  return entry if entry.get('until',0)>time.time() else None

def suspend(k,reason,hard=False,retry=None):
 with guard:
  clock=time.time()
  n=min(4,pauses.get(k,{}).get('count',0)+1)
  hours=min(24,(6 if hard else 3)*2**(n-1))
  until=max(ceil(clock)+hours*3600,retry_time(retry,clock))
  pauses[k]=dict(count=n,until=until,reason=reason)
  put(BOOK,pauses)
 raise Paused(reason)

def begin(old):
 bots.clear();healthy.clear();pauses.clear()
 if BOOK.exists():
  pauses.update(read(BOOK))
  if any(not re.fullmatch('[0-9a-f]{64}',k) or not isinstance(x.get('until'),int)
         or not 1<=x['count']<=4 or not isinstance(x.get('reason'),str) for k,x in pauses.items()):
   raise ValueError('invalid private backoff state')
  return
 # First upgrade only: honor recent explicit refusals from the previous runner.
 for u,x in old.items():
  if not re.search(r'\b(?:403|429)\b|robots 禁止',x.get('error','')):continue
  until=ceil(x.get('ts',0))+21600
  if until<=time.time():continue
  for k in {domain(u),domain(x.get('final') or u)}:
   if pauses.get(k,{}).get('until',0)<until:
    pauses[k]=dict(count=1,until=until,reason='升级前访问受限')
 put(BOOK,pauses)

def exchange(url,headers,rules=None):
 # Never hold two domain locks, including during robots redirects.
 k=domain(url);robot=rules is None
 trace.keys.add(k)
 with locks[k]:
  if active([k]):raise Paused()
  if not robot and not rules.can_fetch('GradWatch',url):
   suspend(k,'robots 禁止',True)
  delay=max(1.5,(rules.crawl_delay('GradWatch') if rules else 0) or 0)
  wait=delay+last.get(k,0)-time.time()
  if wait>60:suspend(k,'robots Crawl-delay',True,str(ceil(wait)))
  if wait>0:time.sleep(wait)
  last[k]=time.time()
  prefix='robots ' if robot else ''
  try:
   with requests.get(url,headers={'User-Agent':'GradWatch/1.0',**headers},
                     timeout=(8,9 if robot else 20),stream=True,allow_redirects=False) as r:
    status=r.status_code;retry=r.headers.get('Retry-After')
    if status in (401,403,429) or status in (502,503,504) or (retry and status>=300):
     suspend(k,prefix+'HTTP '+str(status),bool(retry) or status not in (502,503,504),retry)
    if r.is_redirect:return status,r.headers,None
    if robot:
     if status not in (200,404,410):suspend(k,prefix+str(status),True)
     return status,r.headers,r.content.decode('utf-8-sig','replace') if status==200 else ''
    r.raise_for_status()
    data=bytearray()
    for chunk in r.iter_content(65536):
     data+=chunk
     if len(data)>95000000:raise ValueError('超过95MB')
    with guard:healthy.add(k)
    return status,r.headers,bytes(data)
  except requests.HTTPError:raise
  except requests.RequestException as exc:
   suspend(k,prefix+'网络异常 '+type(exc).__name__)

def policy(base,u):
 with rule_locks[base]:
  if base in bots:return bots[base]
  rb=base+'/robots.txt'
  for _ in range(4):
   status,headers,text=exchange(rb,{})
   if text is not None:
    rp=RobotFileParser();rp.parse(text.splitlines());bots[base]=rp;return rp
   target=urljoin(rb,headers['Location'])
   if (not allowed(target,u) or not urlsplit(target).path.endswith('/robots.txt')
       or (rb.startswith('https:') and not target.startswith('https:'))):
    suspend(domain(base),'robots 规则重定向待核',True)
   rb=target
  suspend(domain(base),'robots 重定向过多',True)

def fetch(u,h):
 v=u
 for _ in range(6):
  if not allowed(v,u) or v.startswith('http:') and u.startswith('https:'):raise ValueError('重定向域待核 '+v)
  if active([domain(v)]):trace.keys.add(domain(v));raise Paused()
  z=urlsplit(v);base=z.scheme+'://'+z.netloc
  status,headers,data=exchange(v,h,policy(base,u))
  if data is not None:return v,status,headers,data
  v=urljoin(v,headers['Location'])
 raise ValueError('重定向过多')

def blocked(u,s):
 return active([domain(u),domain(s.get('final') or u),*s.get('via',[])])

def mark(s,entry):
 if not s.get('deferred') and s.get('error'):s['lastFailure']=s['error']
 s.update(deferred=True,retryAt=stamp(entry['until']),reason=entry['reason'])
 s['error']='退避 · '+entry['reason']+' · 下次允许 '+s['retryAt']+' · 最近成功 '+(stamp(s['lastSuccess']) if s.get('lastSuccess') else '未知')
 return s

terms=r'入試要領|入学者選抜|大学院入試|修士課程|博士前期|博士課程前期|出願書類|入試日程|募集要項|募集要領|募集案内|入試要項|入学試験要項|学生募集|出願要項|出願資格|入試変更|選抜方法|一般選抜|修士課程入試|博士前期課程入試|入試情報|募集事項|youkou|boshu'
def parse(data,v):
 b=bs4.BeautifulSoup(data,'html.parser')
 if not b.select('a[href]') or re.search('Just a moment|Access Denied',str(b.title)):raise ValueError('动态页面或访问受限')
 links={}
 for a in b.select('a[href]'):
  u=urldefrag(urljoin(v,a['href']))[0]
  t=' '.join(a.stripped_strings)[:200]
  if '.pdf' in u.lower() and not re.search(terms,t):t+=' '+(' '.join(a.parent.stripped_strings)[:160])
  if re.search(terms,t+' '+urlsplit(u).path.split('/')[-1],re.I) and u!=v and u.startswith(('https://','http://')):links[u]=t
 for a in b.select('h1,h2,h3,h4,article time,dt'):
  t=' '.join(a.stripped_strings)[:200]
  if relevant(t) and re.search('2028|令和10|募集要項',t):links[re.sub(r'[?&]doing_wp_cron=[0-9.]+$', '',v)+'#notice-'+key(t)]=t
 return links
pdf_lock=threading.Lock()
def inspect(data,ids):
 with pdf_lock,fitz.open(stream=data,filetype='pdf') as d:
  pages=[unicodedata.normalize('NFKC',p.get_text()) for p in d]
 x=re.sub(r'\s','', ''.join(pages));m=re.search(r'(202[678]|令和(?:8|9|10))年(?:度)?4月入学',x[:5000])
 year=(str(int(m[1][2:])+2018) if m[1].startswith('令和') else m[1]) if m else '届别待核'
 rules={'联系':'指導|内諾|事前相談','海外预审':'外国|海外|資格審査','英语':'TOEIC|英語','出愿':'出願|郵送|必着','考试':'試験日|試験時間','面试':'口述|面接','数学':'数学|線形|微分','专业选题':'電気|電子|選択|必答|専門科目'}
 evidence=defaultdict(list)
 for n,p in enumerate(pages):
  for l in p.splitlines():
   for k,pat in rules.items():
    if re.search(pat,re.sub(r'\s','',l)) and len(evidence[k])<60:evidence[k].append([n+1,l.strip()[:260]])
 matched=[]
 for i in ids:
  chunks=re.findall('[一-龠ァ-ヴー]{3,}',routes[i]['course'])
  if any(t in x for t in chunks if t not in ['研究科','博士前期課程','修士課程','博士課程','前期課程'] and not t.endswith('研究科')):matched.append(i)
 return year,dict(evidence),matched,[k for k,p in {'一般':'一般選抜|一般入試|一般入学試験','修士':'修士|博士[（(]?前期','特别':'特別選抜|特別入試','博士后期':'博士後期','外校':'他大学|学外','2027实施':'2027年|令和9年','秋冬':'冬季|第2次','指南':'募集要項|試験要項'}.items() if re.search(p,x)]
def check(item):
 u,ids=item;p=path(u);s=read(p);before=s.get('hash')
 s.update(url=u,ids=ids)
 if not s.get('lastSuccess') and before:
  s['lastSuccess']=s.get('full',0) if s.get('error') else s.get('ts') or s.get('full',0)
 entry=blocked(u,s)
 if entry:
  put(p,mark(s,entry));return s
 trace.keys=set()
 if s.get('error') and not s.get('deferred'):s['lastFailure']=s['error']
 s.pop('retryAt',None);s.pop('reason',None)
 try:
  h={}
  if before and time.time()-s.get('audit',s.get('full',0))<86400:
   if s.get('etag'):h['If-None-Match']=s['etag']
   if s.get('modified'):h['If-Modified-Since']=s['modified']
  v,status,headers,data=fetch(u,h)
  if status==304 and (not before or not h):raise ValueError('缺少缓存原件')
  if status!=304:
   digest=sha(data)
   if data.startswith(b'%PDF'):
    if digest!=before:
     year,e,matched,tags=inspect(data,ids)
     folder=P('archive')/digest[:2];folder.mkdir(exist_ok=True,parents=True)
     f=folder/(digest+'.pdf')
     if not f.exists():
      tmp=f.with_suffix('.part');tmp.write_bytes(data);os.replace(tmp,f)
     s.setdefault('versions',[]).append(dict(hash=digest,file=f.as_posix(),year=year,time=now(),final=v,matched=matched,tags=tags,evidence=e,etag=headers.get('ETag'),modified=headers.get('Last-Modified')))
    s.update(kind='pdf',links={})
   else:
    if s.get('kind')=='pdf' or urlsplit(u).path.lower().endswith('.pdf'):raise ValueError('原件未返回PDF')
    s.update(kind='html',links=parse(data,v))
   s.update(hash=digest,final=v,etag=headers.get('ETag'),modified=headers.get('Last-Modified'),full=time.time())
  if not h and status==200:s['audit']=time.time()
  s.update(error='',lastSuccess=time.time(),verified=now())
 except Paused:
  s['via']=sorted(trace.keys)
  entry=blocked(u,s)
  if not entry:raise
  put(p,mark(s,entry));return s
 except Exception as e:s['error']=str(e)[:350]
 s.update(time=now(),ts=time.time(),deferred=False,via=sorted(trace.keys))
 put(p,s);return s
def parallel(items):
 # One queue per origin, so a slow host cannot occupy the entire pool.
 groups=defaultdict(list)
 for item in items:groups[domain(item[0])].append(item)
 def drain(group):return [check(item) for item in group]
 with cf.ThreadPoolExecutor(6) as ex:
  return [row for group in ex.map(drain,groups.values()) for row in group]
def diff(a,b):
 changes={}
 for k in a.keys()|b.keys():
  old={x[1] for x in a.get(k,[])};new={x[1] for x in b.get(k,[])}
  if old!=new:changes[k]={'before':[x for x in a.get(k,[]) if x[1] not in new],'after':[x for x in b.get(k,[]) if x[1] not in old]}
 return changes
def relevant(t):
 return bool(re.search(terms,t,re.I)) and not re.search('博士後期|博士課程後期|博士課程[(（]後期|経済的負担|外国人博士|学内選抜|推薦のみ|学部入試|社会人専用|外国人留学生特別|内部推薦',t)
def interval(ids):
 return PERIOD
def snapshot():
 return {u:read(path(u)) for u in sources}
def run(force=False,init=False):
 ledger=read(P('ledger.json'));base=read(P('baseline.json'))
 sources.update(ledger.get('extra',{}))
 old=snapshot()
 begin(old)
 done=parallel([(u,ids) for u,ids in sources.items() if not init and not blocked(u,old[u]) and
                (force or old[u].get('deferred') or time.time()-old[u].get('ts',0)>=interval(ids))])
 events=[];seen=set(ledger.get('seen',[]));new={}
 def emit(kind,s,ref,title,notify=False):
  k=key(kind+(s['url'] if kind=='link' else '')+ref)
  if k not in seen:
   seen.add(k);events.append(dict(document=({a:b for a,b in s['versions'][-1].items() if a!='evidence'} if kind=='document' else None),id=k,kind=kind,ids=s['ids'],url=s['url'],ref=ref,title=title,time=now(),notify=False,signal=notify,status='待核'))
 for s in done:
  u=s['url'];prev=old[u] if old[u].get("hash") else base.get(u,{})
  if s['error'] or s['kind']!='html':continue
  for v,t in s['links'].items():
   if not prev.get('hash') and not (re.search('2028|令和10',t+v) or u in ledger.get('extra',{})):continue
   if '#notice-' in v and any(k.endswith('#notice-'+key(t)) for k in prev.get('links',{})):continue
   if key(v+t) in prev.get('anchors',[]) or prev.get('links',{}).get(v)==t or not relevant(t+' '+v.split('/')[-1]):continue
   if not re.search('要項|募集|選抜|出願|試験日|入試変更|2028|令和10|boshu|youkou',t+v,re.I):continue
   emit('link',s,v+' '+t,t)
   if '#notice-' not in v and allowed(v,u) and v not in sources and ('.pdf' in v.lower() or re.search('募集要項|募集案内|出願要項',t)) and len(new)<30:new[v]=sorted(set(new.get(v,[])+s['ids']))
 if new:
  ledger.setdefault('extra',{}).update(new);sources.update(new);children=parallel(list(new.items()));done+=children
  more={}
  for child in children:
   if child.get("error"):continue
   for v,t in child.get('links',{}).items():
    if '.pdf' in v.lower() and relevant(t) and allowed(v,child['url']) and v not in sources and len(more)<30:more[v]=child['ids']
  ledger['extra'].update(more);sources.update(more);done+=parallel(list(more.items()))
 for k in healthy:
  if not active([k]):pauses.pop(k,None)
 put(BOOK,pauses)
 allrows=snapshot()
 for u,x in allrows.items():
  entry=blocked(u,x)
  if entry and not init and (not x.get('deferred') or x.get('retryAt')!=stamp(entry['until'])):
   x.update(url=u,ids=sources[u])
   if not x.get('lastSuccess') and x.get('hash'):
    x['lastSuccess']=x.get('full',0) if x.get('error') else x.get('ts') or x.get('full',0)
   put(path(u),mark(x,entry))
 for s in done:
  if s['error'] or s.get('deferred') or s.get('kind')!='pdf':continue
  u=s['url'];v=s['versions'][-1];prior=old.get(u,{}).get("hash") and old[u] or base.get(u,{})
  if prior.get('hash')==s['hash']:continue
  ref=next((x for x in s['versions'][-2:-1]),None)
  if not ref and v['year']=='2028':
   ref=next((x['versions'][-1] for x in allrows.values() if x.get('versions') and x['hash']!=s['hash'] and set(x['ids'])&set(s['ids']) and x['versions'][-1]['year']=='2027' and '指南' in x['versions'][-1]['tags']),None)
  if ref:v.update(compare=ref['file'],changes=diff(ref['evidence'],v['evidence']))
  tags=v['tags'];strong=bool(v.get('matched')) and '特别' not in tags and '博士后期' not in tags and '2027实施' in tags and v['year']=='2028' and all(k in tags for k in ['修士','一般','指南'])
  if (not prior.get('hash') and not v['evidence']) or prior.get('hash') or u in ledger.get('extra',{}) or strong:
   emit('document',s,s['hash'],v['year']+' / '+','.join(tags),strong and not any(b.get('hash')==s['hash'] for b in base.values()) and bool(v.get('changes') or not prior.get('hash')))
  if allrows[u].get('deferred'):allrows[u]['versions']=s['versions'];s=allrows[u]
  put(path(u),s)
 ledger['seen']=sorted(seen);ledger.setdefault('events',[]).extend(events);put(P('ledger.json'),ledger)
 result=dict(schema=1,time=now(),events=events,candidates=[e for e in ledger['events'] if e['status']=='待核'],errors=[dict(url=u,ids=sources[u],error=x.get('error') or '未检查',retryAt=x.get('retryAt'),reason=x.get('reason'),lastSuccess=stamp(x['lastSuccess']) if x.get('lastSuccess') else None) for u,x in allrows.items() if not x or x.get('error')])
 put(P('result.json'),result);return result
_run=run
def run(force=False,init=False):
 with open('monitor.lock','a+b') as f:
  if os.name=='nt':
   import msvcrt
   f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  else:
   import fcntl
   fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  return _run(force,init)
if __name__=='__main__':
 print(json.dumps(run('--once' in sys.argv,'--init' in sys.argv),ensure_ascii=True))
