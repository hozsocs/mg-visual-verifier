import json,tempfile,unittest,sys,shutil
from pathlib import Path
from PIL import Image
from bridge_manifest import build
from pair_evidence import compare

def fixture(folder,phase):
    folder.mkdir();j=dict(page='https://mestergeneral.hu/bnaresidence/galeria/',widget='a31f2c09',position=1,count=54,phase=phase,old_full='https://mestergeneral.hu/wp-content/uploads/fixture.png',new_full='https://mestergeneral.hu/wp-content/uploads/fixture.webp',old_thumb='https://mestergeneral.hu/wp-content/uploads/fixture-thumb.png',new_thumb='https://mestergeneral.hu/wp-content/uploads/fixture-thumb.webp')
    receipt={'passed':True,'job':j,'media':{k:{'sha256':'a'*64,'dimensions':[8,8]} for k in ('old_full','old_thumb','new_full','new_thumb')},'views':[{'caption':'fixture'},{'caption':'fixture'}]}
    (folder/'receipt.json').write_text(json.dumps(receipt))
    for w in (1366,320):
        for k in ('gallery','lightbox','viewport'):
            Image.new('RGB',(16,16),(50,60,70)).save(folder/f'{phase}-{w}-{k}.png')
class Test(unittest.TestCase):
    def test_exact(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'before',Path(d)/'after';fixture(a,'before');fixture(b,'after')
            record=build(a,'a'*32,1,'b'*40,1);self.assertEqual(len(record['files']),7)
            metrics=compare(a,b);self.assertEqual(len(metrics),4);self.assertTrue(all(x['mae']==0 and x['rmse']==0 for x in metrics.values()))
            (b/'paired-evidence.json').write_text(json.dumps({'passed':True,'screenshots':metrics}));self.assertEqual(len(build(b,'c'*32,2,'b'*40,1)['files']),8)
    def test_gate_fail(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'before',Path(d)/'after';fixture(a,'before');fixture(b,'after')
            with self.assertRaises(ValueError):build(a,'bad',1,'b'*40,1)
            with self.assertRaises(ValueError):build(a,'a'*32,1,'b'*40,2)
            with self.assertRaises(FileNotFoundError):build(b,'a'*32,1,'b'*40,1)
            Image.new('RGB',(16,16),(200,200,200)).save(b/'after-320-lightbox.png')
            with self.assertRaises(AssertionError):compare(a,b)
            (a/'before-320-gallery.png').unlink()
            with self.assertRaises(ValueError):build(a,'a'*32,1,'b'*40,1)
    def test_other_job(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'before',Path(d)/'after';fixture(a,'before');fixture(b,'after');p=b/'receipt.json';x=json.loads(p.read_text());x['job']['position']=2;p.write_text(json.dumps(x))
            with self.assertRaises(AssertionError):compare(a,b)
if __name__=='__main__':unittest.main()
