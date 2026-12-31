"""Run with a private state directory as cwd. No remote credentials required."""
import os,sys,time
import watch as w
P=w.P
def render():
 rows=w.snapshot()
 ledger=w.read(P('ledger.json'))
 reviews=w.read(P('reviews.json'))
 approved=[]
 for e in ledger.get('events',[]):
  r=reviews.get(e['id'],{})
  if (e['kind']=='document' and r.get('decision') in ('published','major')
      and r.get('sha256')==e['ref'] and r.get('route') in e['ids']
      and r.get('cycle')=='2028-04' and r.get('generalExternal') is True
      and r.get('page') and r.get('reason')):
   approved.append(dict(id=e['id'],time=e['time'],source=e['url'],review=r))
 confirmed={x['review']['route'] for x in approved if x['review']['decision']=='published'}
 notes={i for e in ledger.get('events',[]) if e['id'] not in reviews for i in e['ids']}
 cards=[]
 for i,r in w.routes.items():
  urls=[u for u,ids in w.sources.items() if i in ids]
  ok=any(rows[u].get('links') and not rows[u].get('error') for u in urls)
  status='已发布' if i in confirmed or r['target']=='目标正式' else '监测失败' if not ok else '待核' if i in notes or r['target']=='目标公告' else '未检出'
  cards.append(dict(id=i,**{k:v for k,v in r.items() if k!='sources'},urls=urls,status=status))
 display={}
 for u,x in rows.items():
  display[u]={k:x.get(k) for k in ['error','kind','final']}
  display[u]['versions']=[{k:v.get(k) for k in ['hash','time','year','tags','final','changes','compare','file','evidence']} for v in x.get('versions',[])]
 report=dict(cards=cards,sources=display,alerts=approved,events=[{k:e.get(k) for k in ('ids','time','title','url','id')} for e in ledger.get('events',[])[-60:]])
 ticks={}
 for u,x in rows.items():
  if not x:continue
  ticks[w.key(u)]=[int(x.pop(k,0)) for k in ['ts','full','audit']]
  for k in ('time','verified','deferred'):x.pop(k,None)
  w.put(w.path(u),x)
  display[u]['key']=w.key(u)
 w.put(P('ticks.json'),dict(time=w.now(),ticks=ticks))
 w.put(P('dashboard.json'),report);w.put(P('verified.json'),approved)
 if P('dashboard.json').stat().st_size>15000000:raise ValueError('snapshot limit')
if __name__=='__main__':
 w.sources.update(w.read(P('ledger.json')).get('extra',{}))
 for key,vals in w.read(P('ticks.json')).get('ticks',{}).items():
  if not w.re.fullmatch('[0-9a-f]{64}',key):raise ValueError()
  f=P('state')/(key+'.json')
  if f.exists():
   x=w.read(f);x.update(zip(['ts','full','audit'],vals));w.put(f,x)
 if len(w.sources)>350:raise ValueError('source cap')
 if '--render' not in sys.argv:
  if '--force' in sys.argv:os.environ['REFRESH']='1'
  result=w.run('--force' in sys.argv)
  w.put(P('result.json'),{k:result[k] for k in ['time','errors','events']})
 render()
