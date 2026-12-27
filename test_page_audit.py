import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from page_audit import parse_export, InputError, unique_object

BASE = Path(__file__).parent
EX = BASE / "examples"
GOOD = json.loads((EX / "complete.json").read_text())

def cli(doc, *args):
    result = subprocess.run([sys.executable,str(BASE/"page_audit.py"),str(EX/"synthetic.pdf"),
                             str(doc),*args],capture_output=True,text=True)
    report = json.loads(result.stdout) if result.stdout else None
    return result, report

class CliTests(unittest.TestCase):
    def test_complete_with_explicit_blank(self):
        r,o = cli(EX/"complete.json","--allow-blank","4")
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(o["verdict"],"NO_COVERAGE_RED_FLAGS")
        self.assertEqual(o["pages"][2]["source_native_characters"],0)
        self.assertGreater(o["pages"][2]["export_body_characters"],0)
        self.assertIn("OCR correctness not assessed",o["pages"][2]["note"])
        self.assertGreater(o["pages"][4]["export_body_characters"],0)
    def test_unconfirmed_blank_reviews(self):
        r,o = cli(EX/"complete.json")
        self.assertEqual(r.returncode,1)
        self.assertEqual(o["pages"][3]["flags"],["BLANK_LOOKING_UNCONFIRMED"])
    def test_placeholder_record_does_not_prove_content(self):
        r,o = cli(EX/"loss.json","--allow-blank","4")
        self.assertEqual(r.returncode,1)
        self.assertTrue(all(p["page_record_present"] for p in o["pages"]))
        self.assertEqual(o["pages"][1]["flags"],["LOW_NATIVE_TOKEN_OVERLAP"])
        self.assertEqual(o["pages"][2]["flags"],["VISIBLE_MARKS_WITHOUT_TEXT"])
        self.assertEqual(o["pages"][2]["source_native_characters"],0)
        self.assertGreater(o["pages"][2]["dark_pixels_256px"],0)
        self.assertFalse(o["pages"][3]["flags"])
    def test_missing_record_and_content(self):
        r,o = cli(EX/"missing.json","--allow-blank","4")
        self.assertEqual(r.returncode,1)
        self.assertIn("MISSING_PAGE_RECORD",o["pages"][2]["flags"])
    def test_exemption_cannot_hide_visible_marks(self):
        r,o = cli(EX/"loss.json","--allow-blank","3","--allow-blank","4")
        self.assertEqual(r.returncode,1)
        self.assertIn("BLANK_EXEMPTION_CONFLICT",o["pages"][2]["flags"])
    def test_exemption_cannot_hide_source_text(self):
        r,o = cli(EX/"loss.json","--allow-blank","1","--allow-blank","4")
        self.assertEqual(r.returncode,1)
        self.assertIn("BLANK_EXEMPTION_CONFLICT",o["pages"][0]["flags"])
    def test_invalid_argument_fails_without_report(self):
        r,o = cli(EX/"complete.json","--allow-blank","6")
        self.assertEqual(r.returncode,2)
        self.assertIsNone(o)
    def test_native_page_completely_missing(self):
        doc=copy.deepcopy(GOOD)
        doc["body"]["children"].remove({"$ref":"#/texts/1"})
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"modified.json"
            path.write_text(json.dumps(doc))
            r,o=cli(path,"--allow-blank","4")
        self.assertEqual(r.returncode,1)
        self.assertIn("SOURCE_TEXT_MISSING",o["pages"][1]["flags"])
    def test_malformed_export_no_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"duplicate.json"
            path.write_text('{"pages": {}, "pages": {}}')
            r,o=cli(path)
        self.assertEqual(r.returncode,2)
        self.assertIsNone(o)
        self.assertIn("duplicate",r.stderr)

class ParsingTests(unittest.TestCase):
    def test_duplicate_ref(self):
        d=copy.deepcopy(GOOD)
        d["body"]["children"].append(d["body"]["children"][0])
        with self.assertRaises(InputError):
            parse_export(d,5)
    def test_bad_page_number(self):
        d=copy.deepcopy(GOOD)
        d["pages"]["3"]["page_no"]=2
        with self.assertRaises(InputError):
            parse_export(d,5)
    def test_bad_ref(self):
        d=copy.deepcopy(GOOD)
        d["body"]["children"].append({"$ref":"#/texts/99"})
        with self.assertRaises(InputError):
            parse_export(d,5)
    def test_missing_provenance(self):
        d=copy.deepcopy(GOOD)
        d["texts"][0]["prov"]=[]
        _,chunks,_,notes=parse_export(d,5)
        self.assertEqual(chunks[1],[])
        self.assertEqual(len(notes),1)
    def test_non_body_unlinked_text_not_counted(self):
        d=copy.deepcopy(GOOD)
        d["body"]["children"].remove({"$ref":"#/texts/1"})
        _,chunks,_,_=parse_export(d,5)
        self.assertEqual(chunks[2],[])
    def test_multpage_text_requires_ranges(self):
        d=copy.deepcopy(GOOD)
        d["texts"][0]["prov"].append({"page_no":2})
        _,chunks,uncertainty,_=parse_export(d,5)
        self.assertEqual(chunks[1],[])
        self.assertIn("AMBIGUOUS_MULTIPAGE_TEXT",uncertainty[2])
    def test_multpage_ranges_do_not_credit_unmapped_text(self):
        d=copy.deepcopy(GOOD)
        t=d["texts"][0]
        t["text"]=t["orig"]="First Second"
        t["prov"]=[{"page_no":1,"charspan":[0,5]},{"page_no":2,"charspan":[6,12]}]
        _,chunks,uncertainty,_=parse_export(d,5)
        self.assertEqual(chunks[1],["First"])
        self.assertIn("Second",chunks[2])
        self.assertFalse(uncertainty[1])
        t["prov"][1]["charspan"]=[7,12]
        _,chunks,uncertainty,_=parse_export(d,5)
        self.assertEqual(chunks[1],[])
        self.assertIn("AMBIGUOUS_MULTIPAGE_TEXT",uncertainty[2])
    def test_multpage_table_not_credited_to_both(self):
        d=copy.deepcopy(GOOD)
        d["tables"][0]["prov"].append({"page_no":4})
        _,chunks,uncertainty,_=parse_export(d,5)
        self.assertEqual(chunks[5],[])
        self.assertIn("AMBIGUOUS_MULTIPAGE_TABLE",uncertainty[4])
    def test_furniture_not_counted(self):
        d=copy.deepcopy(GOOD)
        d["texts"][0]["content_layer"]="furniture"
        _,chunks,_,_=parse_export(d,5)
        self.assertEqual(chunks[1],[])
    def test_duplicate_keys(self):
        with self.assertRaises(InputError):
            json.loads('{"x":1,"x":2}',object_pairs_hook=unique_object)

if __name__=="__main__":
    unittest.main()
