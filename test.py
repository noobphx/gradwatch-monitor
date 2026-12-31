"""Offline regression check with synthetic documents."""
import tempfile,os,json
from pathlib import Path
with tempfile.TemporaryDirectory() as td:
 base=Path.cwd()
 os.chdir(td)
 p=Path('routes.json')
 p.write_text(json.dumps({'demo':dict(school='示例大学',course='電気電子工学',target='目标待核',season='主表',date='',sources={'https://example.invalid/index':'入口'})}),'utf8')
 import watch as w,scan
 def pdf(score):
  with w.fitz.open() as d:
   d.new_page().insert_text((40,40),'2028年4月入学 2027年 修士 一般選抜 募集要項 電気電子工学\nTOEIC '+score,fontname='japan')
   return d.tobytes()
 a=next(iter(w.sources));b=a+'.pdf'
 data={a:b'<a href="/other">tour</a>'}
 def fetch(u,h):return u,200,{'ETag':'x'},data[u]
 w.fetch=fetch
 assert not w.run(True)['events']
 data[a]+='<a href="index.pdf">募集要項 2028</a>'.encode()
 data[b]=pdf('600')
 events=w.run(True)['events']
 assert len(events)==2 and all(not e['notify'] for e in events)
 assert not w.run(True)['events']
 data[b]=pdf('800')
 event,=w.run(True)['events']
 assert event['document']['changes']['英语']['after'][0][0]==1
 scan.render()
 assert not w.read(Path('verified.json'))
 r=dict(decision='published',sha256=event['ref'],route='demo',cycle='2028-04',generalExternal=True,page=1,reason='synthetic')
 w.put(Path('reviews.json'),{event['id']:r})
 scan.render()
 assert len(w.read(Path('verified.json')))==1
 assert len(w.read(w.path(b))['versions'])==2
 os.chdir(base)
print('PASS candidate, duplicate, replacement, approval')
