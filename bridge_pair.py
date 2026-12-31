"""Pair the exact before run with an after run, using the existing pixel gate."""
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
from pair_evidence import compare
REPO='hozsocs/mg-visual-verifier'
def require(ok,msg):
    if not ok: raise ValueError(msg)
def gh(*args):
    return subprocess.check_output(['gh',*args,'--repo',REPO],text=True,timeout=60)
def pair(after,before_run,before_nonce,head):
    require(before_run.isdecimal() and int(before_run)>0,'invalid prior run')
    meta=json.loads(gh('run','view',before_run,'--json','status,conclusion,headSha,workflowName,event,attempt,displayTitle'))
    require(meta['status']=='completed' and meta['conclusion']=='success' and meta['headSha']==head and meta['workflowName']=='Server requested exact gallery evidence' and meta['event']=='workflow_dispatch' and meta['attempt']==1 and meta['displayTitle']=='MG visual '+before_nonce,'before run mismatch')
    with tempfile.TemporaryDirectory() as td:
        gh('run','download',before_run,'--name','mg-server-visual-evidence','--dir',td)
        folder=Path(td)
        raw=(folder/'bridge-manifest.json').read_bytes()
        m=json.loads(raw)
        require(m['nonce']==before_nonce and m['head_sha']==head and m['run_id']==int(before_run) and m['run_attempt']==1,'before manifest mismatch')
        required={'receipt.json'} | {f'before-{w}-{k}.png' for w in (1366,320) for k in ('gallery','lightbox','viewport')}
        require(m.get('schema')==1 and set(m['files'])==required, 'incomplete before manifest')
        require(m['job']==json.loads((folder/'receipt.json').read_text())['job'], 'manifest job mismatch')
        for name,f in m['files'].items():
            require(Path(name).name==name,'unsafe evidence file')
            data=(folder/name).read_bytes()
            require(len(data)==f['bytes'] and hashlib.sha256(data).hexdigest()==f['sha256'],'before evidence mismatch')
        result=compare(folder,Path(after))
        return {'passed':True,'before_run':int(before_run),'before_nonce':before_nonce,'before_manifest_sha256':hashlib.sha256(raw).hexdigest(),'screenshots':result}
if __name__=='__main__':
    result=pair(*sys.argv[1:]);(Path(sys.argv[1])/'paired-evidence.json').write_text(json.dumps(result,indent=2))
