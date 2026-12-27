import copy
import io
import json
import unittest
from pathlib import Path
from PIL import Image
from verify import compare_pixels, public_url, validate_job

def pic(fmt,size=(20,15),color=(80,90,100,255)):
    f=io.BytesIO()
    Image.new("RGBA",size,color).save(f,format=fmt,lossless=True)
    return f.getvalue()

class VerificationTests(unittest.TestCase):
    def setUp(self): self.job=json.loads(Path("job.json").read_text())
    def test_valid(self): self.assertEqual(validate_job(self.job)["position"],13)
    def test_external_host(self):
        with self.assertRaises(AssertionError): public_url("https://example.com/image.png",media=True)
    def test_private_routes(self):
        with self.assertRaises(AssertionError): public_url("https://mestergeneral.hu/wp-admin/")
    def test_query_secret(self):
        with self.assertRaises(AssertionError): public_url("https://mestergeneral.hu/?token=secret")
    def test_bad_slide(self):
        j=copy.copy(self.job);j["position"]=55
        with self.assertRaises(AssertionError): validate_job(j)
    def test_extra_fields(self):
        j=copy.copy(self.job);j["password"]="no"
        with self.assertRaises(AssertionError): validate_job(j)
    def test_matching_lossless(self):
        self.assertEqual(compare_pixels(pic("PNG"),pic("WEBP"))["rmse"],0)
    def test_resize(self):
        with self.assertRaises(AssertionError): compare_pixels(pic("PNG"),pic("WEBP",(21,15)))
    def test_changed_picture(self):
        with self.assertRaises(AssertionError): compare_pixels(pic("PNG"),pic("WEBP",color=(255,255,255,255)))
    def test_changed_alpha(self):
        with self.assertRaises(AssertionError): compare_pixels(pic("PNG"),pic("WEBP",color=(80,90,100,120)))

if __name__=="__main__": unittest.main()
