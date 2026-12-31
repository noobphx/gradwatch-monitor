"""Only this process handles the remote credential. No untrusted paths as commands."""
import json,os,sys,base64,subprocess,tempfile,re,time,shutil
from pathlib import Path
import requests
here=Path(__file__).resolve().parent
def git(d,*args,auth=None):
 env={'PATH':os.environ['PATH'],'HOME':str(d.parent),'GIT_TERMINAL_PROMPT':'0','GIT_CONFIG_NOSYSTEM':'1','GIT_AUTHOR_NAME':'monitor','GIT_AUTHOR_EMAIL':'monitor@localhost','GIT_COMMITTER_NAME':'monitor','GIT_COMMITTER_EMAIL':'monitor@localhost'}
 if auth:env.update(GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='http.https://github.com/.extraheader',GIT_CONFIG_VALUE_0='Authorization: Basic '+auth)
 return subprocess.check_output(['git',*args],cwd=d,env=env,stderr=subprocess.DEVNULL,timeout=150).decode().strip()
def cycle(d,url,auth,force=False):
 for n in range(2):
  try:
   git(d.parent,'clone','--no-checkout','--depth=1','--filter=blob:none','--single-branch','--branch','main',url,d.name,auth=auth);break
  except subprocess.CalledProcessError:
   if n:raise
   if d.exists():shutil.rmtree(d)
   time.sleep(5)
 git(d,'sparse-checkout','set','--no-cone','/*','!/archive/',auth=auth)
 git(d,'checkout','main',auth=auth)
 if any(f.is_symlink() for f in d.rglob('*')):raise ValueError()
 if not all((d/f).is_file() for f in ['routes.json','baseline.json','reviews.json','ledger.json']):raise ValueError()
 with tempfile.TemporaryDirectory() as td:
  # Separate worktree with no remote configuration or git directory.
  work=Path(td)
  for f in ['routes.json','baseline.json','reviews.json','ledger.json','state']:
   if (d/f).is_dir():shutil.copytree(d/f,work/f)
   else:shutil.copyfile(d/f,work/f)
  for f in ('ticks.json','backoff.json'):
   if (d/f).exists():shutil.copyfile(d/f,work/f)
  interrupted=False
  try:
   subprocess.run([sys.executable,'-E','-s',str(here/'scan.py')]+(['--force'] if force else []),cwd=work,env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','LD_LIBRARY_PATH') if k in os.environ},timeout=840,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
   # Preserve only stricter pauses on abort, never partial event or archive data.
   interrupted=True
  if any(f.is_symlink() for f in work.rglob('*')):raise ValueError()
  if interrupted:
   target=d/'backoff.json'
   previous=json.loads(target.read_text('utf8')) if target.exists() else {}
   for k,x in json.loads((work/'backoff.json').read_text('utf8')).items():
    if x['until']>previous.get(k,{}).get('until',0):previous[k]=x
   target.write_text(json.dumps(previous,indent=1),'utf8')
   paths=['backoff.json']
  else:
   paths=[]
   for f in work.rglob('*'):
    name=f.relative_to(work).as_posix()
    if not re.fullmatch(r'(?:ledger|ticks|backoff|verified|dashboard|result)\.json|state/[a-f0-9]{64}\.json|archive/[a-f0-9]{2}/[a-f0-9]{64}\.pdf',name):continue
    (d/name).parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(f,d/name);paths.append(name)
   if 'dashboard.json' not in paths:raise ValueError()
 if sum((d/name).stat().st_size for name in paths)>180000000:raise ValueError()
 git(d,'add','--sparse','--',*paths,auth=auth)
 if not git(d,'diff','--cached','--name-only'):
  if interrupted:raise RuntimeError()
  return
 git(d,'commit','-qm','Refresh monitor',auth=auth)
 for n in range(2):
  try:git(d,'push','origin','HEAD:refs/heads/main',auth=auth);break
  except subprocess.CalledProcessError:
   if n:raise
   time.sleep(6)
 if interrupted:raise RuntimeError()
def main():
 repo=os.environ.pop('STATE_REPO')
 token=os.environ.pop('STATE_TOKEN')
 if not re.fullmatch('[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+',repo):raise ValueError()
 meta=requests.get('https://api.github.com/repos/'+repo,headers={'Authorization':'Bearer '+token},allow_redirects=False,timeout=20).json()
 if meta.get('private')!=True or meta['full_name'].lower()!=repo.lower() or meta['size']>750000 or meta['default_branch']!='main':raise ValueError()
 auth=base64.b64encode(('x-access-token:'+token).encode()).decode()
 with tempfile.TemporaryDirectory() as td:cycle(Path(td)/'data','https://github.com/'+repo+'.git',auth,os.getenv('FORCE')=='true')
if __name__=='__main__':
 try:main()
 except Exception:sys.exit('Monitor failed. Check credentials, quota, connectivity or concurrent updates.')
