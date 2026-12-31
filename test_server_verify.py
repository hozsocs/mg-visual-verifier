import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from test_bridge import fixture
from server_verify import validate, check_labels
from bridge_manifest import build
from bridge_pair import pair
import shutil

class ServerTests(unittest.TestCase):
    def test_positions(self):
        labels=[f'{i} / 54' for i in range(1,55)]
        check_labels(labels[::-1])
        for bad in (labels[:53],labels[1:]+labels[1:2],labels+['extra']):
            with self.assertRaises(AssertionError):check_labels(bad)

    def test_dispatch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'before'
            fixture(root,'before')
            job=json.loads((root/'receipt.json').read_text())['job']
            for key in ('new_full','new_thumb','old_full','old_thumb'):
                job[key]=job[key].replace('uploads/','uploads/2000/01/')
            args=[json.dumps(job),'a'*32,'','','refs/tags/mg-visual-bridge-v1','1']
            self.assertEqual(validate(*args),job)
            for i,wrong in [(0,json.dumps(dict(job,count=53))),(1,'bad'),(2,'9'),(4,'refs/heads/main'),(5,'2'),(0,json.dumps(dict(job,phase='after')))]:
                bad=args.copy()
                bad[i]=wrong
                with self.assertRaises(AssertionError):validate(*bad)
            args[:4]=[json.dumps(dict(job,phase='after')),'b'*32,'123','a'*32]
            self.assertEqual(validate(*args)['phase'],'after')

    def test_previous_download(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'before',Path(d)/'after'
            fixture(a,'before')
            fixture(b,'after')
            head='b'*40
            nonce='a'*32
            record=build(a,nonce,123,head,1)
            p=a/'bridge-manifest.json'
            p.write_text(json.dumps(record))
            def gh(*args):
                if args[1]=='view':
                    return json.dumps(dict(status='completed',conclusion='success',headSha=head,workflowName='Server requested exact gallery evidence',event='workflow_dispatch',attempt=1,displayTitle='MG visual '+nonce))
                shutil.copytree(a,args[-1],dirs_exist_ok=True)
            with patch('bridge_pair.gh',gh):
                self.assertTrue(pair(b,'123',nonce,head)['passed'])
                with self.assertRaises(ValueError):pair(b,'124',nonce,head)
                del record['files']['before-320-gallery.png']
                p.write_text(json.dumps(record))
                with self.assertRaises(ValueError):pair(b,'123',nonce,head)

if __name__=='__main__':unittest.main()
