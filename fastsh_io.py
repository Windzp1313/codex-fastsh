"""Codex Windows stdio bridge. No command or permission field is accepted from callers."""
import sys, os, re, json, subprocess as sp, hashlib, stat, tempfile, threading, queue
from pathlib import Path
from urllib.parse import urlsplit, unquote

FAST = Path(__file__).resolve().with_name('fastsh.exe')
sys.path.insert(0, str(FAST.parent))
from builds import current_build
DIGEST = current_build()[1]
VERSION = '2026-07-28'
SELF = Path(__file__).resolve()
ROOT = Path.cwd().resolve()
MAXOUT = 65536

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def obj(**fields):
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)

def array(item):
    return dict(type='array',items=item,minItems=1,maxItems=64)

S = {'type':'string','minLength':1,'maxLength':512}
def tool(name,desc,schema,read=True):
    return dict(name=name,description=desc,inputSchema=schema,
                annotations=dict(readOnlyHint=read,destructiveHint=not read,openWorldHint=False))
TOOLS = [
    tool('read_files','Read small UTF-8 files, relative to current Codex directory. Up to 48 KiB in all.',obj(paths=array(S))),
    tool('search_files','Batch fixed-text searches. Each query specifies a relative folder (. allowed), a literal term and a filename glob such as *.py. Returns matching file names. No shell input.',obj(queries=array(obj(folder=S,term=S,glob=S)))),
    tool('list_files','List matching file names in project folders. Use . for current directory.',obj(queries=array(obj(folder=S,glob=S)))),
    tool('copy_files','Copy independent regular files to NEW paths under existing project folders. No overwrite. Verify SHA256. Not atomic as a group. No metadata guarantee.',obj(files=array(obj(source=S,target=S))),False)]
def out(value):
    sys.stdout.buffer.write((json.dumps(value,ensure_ascii=False)+'\n').encode())
    sys.stdout.buffer.flush()
def result(text,bad=False):
    return dict(content=[dict(type='text',text=text)],isError=bad,resultType='complete')
def close(p):
    if not p:return
    try:
        p.stdin.close()
        p.wait(timeout=4)
    except (OSError,sp.TimeoutExpired):
        p.terminate()
        p.wait(timeout=4)
class Channel:
    def __init__(self,args):
        self.p=sp.Popen(args,cwd=ROOT,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL)
        self.q=queue.Queue()
        threading.Thread(target=self.read,daemon=True).start()
    def read(self):
        try:
            for line in self.p.stdout:self.q.put(line)
        finally:self.q.put(None)
    def ask(self,data):
        self.p.stdin.write((json.dumps(data,ensure_ascii=False)+'\n').encode())
        self.p.stdin.flush()
        while True:
            item=self.q.get(timeout=80)
            require(item,'sandbox process stopped; check results before retrying')
            rsp=json.loads(item)
            if rsp.get('id')==data['id']:return rsp
    def close(self):close(self.p)

def server():
    child=identity=None
    try:
        for line in sys.stdin.buffer:
            req=json.loads(line)
            if 'id' not in req:continue
            op=req.get('method')
            try:
                if op in ('initialize','server/discover'):
                    caps={'tools':{},'experimental':{'codex/sandbox-state':{}}}
                    info=dict(name='fastsh_io',version='1.0.0')
                    if op=='initialize':
                        val=dict(protocolVersion='2025-11-25',serverInfo=info,capabilities=caps)
                    else:
                        val=dict(resultType='complete',supportedVersions=[VERSION],capabilities=caps,
                                 ttlMs=0,cacheScope='private',_meta={'io.modelcontextprotocol/serverInfo':info})
                elif op=='tools/list':val=dict(resultType='complete',tools=TOOLS)
                elif op in ('resources/list','resources/templates/list'):
                    val={'resources' if op=='resources/list' else 'resourceTemplates':[]}
                elif op=='ping':val={}
                elif op=='tools/call':
                    params=req['params']; meta=params.get('_meta',{})
                    state=meta.get('codex/sandbox-state')
                    exe=meta.get('codex/sandbox-launcher',{}).get('codexExecutable')
                    require(state and exe and Path(exe).is_absolute() and Path(exe).name.lower()=='codex.exe','No Codex sandbox launcher or state')
                    uri=urlsplit(state['sandboxCwd'])
                    require(uri.scheme=='file' and not uri.netloc and Path(unquote(uri.path).lstrip('/')).resolve()==ROOT,'Workspace mismatch')
                    require(ROOT.parent!=ROOT and ROOT!=Path.home().resolve() and not str(ROOT).startswith('\\\\'),'Use a local project directory')
                    key=(exe,json.dumps(state,sort_keys=True),meta.get('threadId'))
                    if child is None or key!=identity or child.p.poll() is not None:
                        if child:child.close()
                        child=identity=None
                        child=Channel([exe,'sandbox','--sandbox-state-json',json.dumps(state,ensure_ascii=False,separators=(',',':')),'--',sys.executable,'-I','-B','-X','utf8',SELF,'worker',str(ROOT)])
                        identity=key
                    val=child.ask(dict(id=req['id'],name=params['name'],args=params.get('arguments',{})))['result']
                else:
                    out(dict(jsonrpc='2.0',id=req['id'],error=dict(code=-32601,message='unsupported')))
                    continue
            except Exception as e:
                if child:child.close()
                child=identity=None
                val=result(f'{type(e).__name__}: {e}; no automatic retry',True)
            out(dict(jsonrpc='2.0',id=req['id'],result=val))
    finally:
        if child:child.close()

# The following code runs inside the sandbox. All paths are project relative.
def pathcheck(s,kind):
    require(type(s) is str and 0<len(s)<=512,'Invalid path')
    if s=='.' and kind=='dir':return ROOT
    parts=s.replace('\\','/').split('/')
    p=ROOT
    for i,v in enumerate(parts):
        require(re.fullmatch(r'[\w .()+,%@-]+',v) and not v.startswith(('.',' ')) and not v.endswith(('.',' ')) and not os.path.isreserved(v),'Unsafe path segment')
        require(v.lower() not in ('credentials','id_rsa','id_ed25519','credentials.json','auth.json') and not v.lower().endswith(('.key','.pem','.pfx')),'Protected path')
        p=p/v
        if kind=='new' and i==len(parts)-1:
            require(not os.path.lexists(p),'Target already exists')
        else:
            st=p.lstat()
            require(not st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,'Links and junctions not supported')
            if i<len(parts)-1 or kind=='dir':require(stat.S_ISDIR(st.st_mode),'Expected folder')
            else:require(stat.S_ISREG(st.st_mode) and st.st_nlink==1,'Expected unlinked regular file')
    require(p.resolve().is_relative_to(ROOT),'Outside workspace')
    return p

def quote(p):
    rel=p.relative_to(ROOT).as_posix()
    return "'./"+rel+"'" if rel!='.' else "'.'"

def validate(name,args):
    schema=next((t['inputSchema'] for t in TOOLS if t['name']==name),None)
    require(schema is not None,'Unknown operation')
    def walk(s,x):
        if s['type']=='string':
            require(type(x)==str and 0<len(x)<=512,'Bad string')
        elif s['type']=='array':
            require(type(x)==list and 1<=len(x)<=64,'Batch size 1..64')
            for v in x:walk(s['items'],v)
        else:
            require(type(x)==dict and x.keys()==s['properties'].keys(),'Unexpected or missing fields')
            for k,v in x.items():walk(s['properties'][k],v)
    walk(schema,args)

class Engine:
    def __init__(self):
        require(Path(sys.argv[2])==ROOT,'Worker location mismatch')
        require(digest(FAST)==DIGEST,'Unexpected fastsh version')
        self.fast=Channel([FAST,'mcp','--root',ROOT])
        self.seq=0
        self.request('server/discover')
    def request(self,op,**kw):
        self.seq+=1
        meta={'io.modelcontextprotocol/protocolVersion':VERSION,'io.modelcontextprotocol/clientCapabilities':{},
              'io.modelcontextprotocol/clientInfo':{'name':'codex_io','version':'1'}}
        r=self.fast.ask(dict(jsonrpc='2.0',id=self.seq,method=op,params=dict(_meta=meta,**kw)))
        require('result' in r,'fastsh RPC error')
        return r['result']
    def run(self,jobs,query=False):
        r=self.request('tools/call',name='run_batch',arguments=dict(cmds=jobs,cwd=str(ROOT),compact=False,max_output_bytes=MAXOUT,timeout_ms=50000))
        text='\n'.join(x['text'] for x in r.get('content',[]) if x.get('type')=='text')
        require('clipped at' not in text and 'full batch saved' not in text and f'{len(jobs)} built-in' in text,'Truncated or incomplete output. Narrow the request.')
        if query:
            # rg exit 1 is normal only for an empty result without diagnostics.
            body=text.rsplit('\n\n[',1)[0]
            parts=re.split(r'(?m)^=== \[\d+\] .*? ===\r?\n',body)[1:]
            fail=len(parts)!=len(jobs)
            for s in parts:
                if not re.search(r'\[\d+ms · built-in\]\s*$',s) and not re.fullmatch(r'\s*\[\d+ms · built-in · exit 1\]\s*',s):fail=True
                if '· error' in s or 'blocked by --root' in s:fail=True
            return result(text,fail)
        return result(text,bool(r.get('isError') or ' failed]' in text or '· exit ' in text or '· error' in text))
    def execute(self,name,args):
        validate(name,args)
        if name=='read_files':
            paths=[pathcheck(s,'file') for s in args['paths']]
            require(sum(p.stat().st_size for p in paths)<49152,'Use a smaller batch')
            for p in paths:
                data=p.read_bytes()
                require(b'\x00' not in data,'Binary or UTF-16: use PowerShell')
                data.decode('utf-8-sig')
            return self.run(['cat '+quote(p) for p in paths])
        if name in ('search_files','list_files'):
            jobs=[]
            for q in args['queries']:
                folder=quote(pathcheck(q['folder'],'dir'))
                pat=q['glob']
                require(re.fullmatch(r'[\w*?. -]+',pat) and not pat.startswith('.'),'Simple filename globs only')
                prefix='rg --files'
                if name=='search_files':
                    term=q['term']
                    require(re.fullmatch(r'[\w .,:+@=/()-]+',term),'Use native search for special syntax')
                    prefix=f"rg -l -F -e '{term}'"
                jobs.append(prefix+f" -g '{pat}' -g '!**/{{.git,.codex,node_modules,venv,.venv,__pycache__,site-packages}}/**' "+folder)
            return self.run(jobs,True)
        pairs=[(pathcheck(x['source'],'file'),pathcheck(x['target'],'new')) for x in args['files']]
        require(len({t for _,t in pairs})==len(pairs),'Duplicate target')
        staged=[];done=[]
        try:
            for s,d in pairs:
                fd,tmp=tempfile.mkstemp(prefix='fsio_',suffix='.tmp',dir=d.parent)
                os.close(fd)
                staged.append(Path(tmp))
            res=self.run(['cp '+quote(s)+' '+quote(tmp) for (s,_),tmp in zip(pairs,staged)])
            if res['isError']:return res
            hashes=[digest(s) for s,d in pairs]
            for t,h in zip(staged,hashes):require(digest(t)==h,'Copy digest mismatch')
            for (s,d),t,h in zip(pairs,staged,hashes):
                pathcheck(str(d.relative_to(ROOT)),'new')
                os.rename(t,d) # Windows refuses existing targets
                done.append(dict(target=d.relative_to(ROOT).as_posix(),sha256=h))
            return result(json.dumps(done,ensure_ascii=False))
        except Exception as ex:
            return result(f'{ex}; already committed: {done}; check state before retry',True)
        finally:
            for t in staged:t.unlink(missing_ok=True)

def worker():
    engine=Engine()
    try:
        for line in sys.stdin.buffer:
            req=json.loads(line)
            try:val=engine.execute(req['name'],req['args'])
            except Exception as err:val=result(f'{type(err).__name__}: {err}',True)
            out(dict(id=req['id'],result=val))
    finally:engine.fast.close()
if __name__=='__main__':
    if sys.argv[1:2]==['worker']:worker()
    else:server()
