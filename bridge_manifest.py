"""Build a manifest for one exact public verification job; no WordPress access."""
import hashlib
import json
import re
import sys
from pathlib import Path
from PIL import Image

MAX_TOTAL = 24 * 1024 * 1024

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def build(directory, nonce, run_id, head, attempt):
    require(re.fullmatch(r'[a-f0-9]{32}', nonce), 'Invalid correlation nonce')
    require(re.fullmatch(r'[a-f0-9]{40}', head), 'Invalid code revision')
    require(type(run_id) is int and run_id > 0 and attempt == 1, 'Invalid run or attempt')
    directory = Path(directory)
    receipt = json.loads((directory / 'receipt.json').read_text())
    require(receipt.get('passed') is True, 'Verifier did not pass')
    job = receipt['job']
    phase = job['phase']
    require(phase in ('before','after'), 'Invalid phase')
    require(job['page'] == 'https://mestergeneral.hu/bnaresidence/galeria/' and job['widget'] == 'a31f2c09' and job['count'] == 54, 'Unsupported exact gallery scope')
    names = ['receipt.json'] + [f'{phase}-{width}-{kind}.png' for width in (1366,320) for kind in ('gallery','lightbox','viewport')]
    if phase == "after":
        pair = json.loads((directory / "paired-evidence.json").read_text())
        require(pair.get("passed") is True, "Missing successful exact screenshot pair")
        names.append("paired-evidence.json")
    result = {'schema':1,'nonce':nonce,'run_id':run_id,'head_sha':head,'run_attempt':attempt,'job':job,'files':{}}
    total = 0
    for name in names:
        p = directory / name
        require(p.is_file() and not p.is_symlink(), 'Missing or unsafe evidence file')
        data = p.read_bytes()
        total += len(data)
        require(0 < len(data) and total <= MAX_TOTAL, 'Evidence too large')
        row = {'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
        if name.endswith('.png'):
            with Image.open(p) as image:
                require(image.format == 'PNG' and 0 < image.width <= 4096 and 0 < image.height <= 4096, 'Invalid screenshot')
                row['dimensions'] = list(image.size)
                image.verify()
        result['files'][name] = row
    return result

if __name__ == '__main__':
    d,nonce,run_id,head,attempt=sys.argv[1:]
    out=build(d,nonce,int(run_id),head,int(attempt))
    (Path(d)/'bridge-manifest.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
