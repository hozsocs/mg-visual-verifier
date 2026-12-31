"""Entry point for read-only dispatches to the pinned public gallery verifier."""
import json
import os
import re
import sys
from pathlib import Path
import verify

def validate(data, nonce, before_run, before_nonce, ref, attempt):
    require = verify.require
    require(re.fullmatch(r'refs/tags/mg-visual-bridge-v[0-9]+', ref) and attempt == '1', 'Pinned tag and first attempt required')
    require(re.fullmatch('[a-f0-9]{32}',nonce), 'Invalid nonce')
    job = verify.validate_job(json.loads(data))
    require(job['page']=='https://mestergeneral.hu/bnaresidence/galeria/' and
            job['widget']=='a31f2c09' and job['count']==54, 'Unsupported gallery')
    for kind in ('thumb','full'):
        old = job['old_'+kind]
        require(re.fullmatch(r'https://mestergeneral\.hu/wp-content/uploads/[0-9]{4}/[0-9]{2}/[\w.-]+\.(?:png|jpe?g)', old, re.I)
                and job['new_'+kind] == old.rsplit('.',1)[0]+'.webp', 'Unsupported media pair')
    require(job['old_full']!=job['old_thumb'], 'Duplicate media')
    if job['phase']=='before':
        require(not before_run and not before_nonce, 'Unexpected prior evidence')
    else:
        require(re.fullmatch('[1-9][0-9]{0,15}',before_run) and
                re.fullmatch('[a-f0-9]{32}',before_nonce) and before_nonce!=nonce, 'Missing or invalid prior evidence')
    return job

def check_labels(labels):
    verify.require(len(labels)==54 and set(labels)=={f'{i} / 54' for i in range(1,55)}, 'Expected 54 distinct slides')

select_original = verify.select_slide
def select_exact(page, widget, slide, job):
    items = widget.locator('.swiper-slide:not(.swiper-slide-duplicate)')
    check_labels(items.evaluate_all("ss => ss.map(x => x.getAttribute('aria-label'))"))
    return select_original(page,widget,slide,job)

if __name__=='__main__':
    e=os.environ
    job=validate(e['EXACT_JOB'], e['EXACT_NONCE'], e.get('BEFORE_RUN',''), e.get('BEFORE_NONCE',''), e['GITHUB_REF'], e['GITHUB_RUN_ATTEMPT'])
    Path('dispatch-job.json').write_text(json.dumps(job))
    sys.argv=['verify.py','dispatch-job.json']
    verify.select_slide=select_exact
    sys.exit(verify.main())
