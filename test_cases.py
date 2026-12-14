"""Regression tests. All changes happen on private copies, never the originals."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from check_cases import ROOT, check, load, same_numbers


class DatasetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for folder in ("samples","references","fixtures"):
            shutil.copytree(ROOT/folder,self.root/folder)
        self.cases,self.terms = load()
        self.by_id = {c["id"]: c for c in self.cases}

    def change(self, idx, old, new, *, valid=False):
        case = self.by_id[idx]
        ref = self.root/case["reference"]
        original = ref.read_text(encoding="utf-8")
        self.assertIn(old, original)
        try:
            ref.write_text(original.replace(old,new), encoding="utf-8")
            if valid:
                check(case,self.terms,self.root)
            else:
                with self.assertRaises(ValueError):
                    check(case,self.terms,self.root)
        finally:
            ref.write_text(original,encoding="utf-8")

    def test_baseline(self):
        for c in self.cases:
            with self.subTest(case=c["id"]):
                check(c,self.terms,self.root)

    def test_equivalent_time(self):
        for t in ("7:30","7.30","07.30"):
            with self.subTest(time=t):
                self.change("04","07:30",t,valid=True)

    def test_english_plural(self):
        self.change("01","onion","onions",valid=True)
        self.change("03","a receipt","receipts",valid=True)
        self.change("03","The online store is open.", "The online store is open. No e-shops.")

    def test_unlisted_english_forms(self):
        for case, before, after in [
            ("01","onion","oniones"), ("01","onion","onioneses"), ("01","lentils","lentilss"),
            ("03","receipt","receiptes"), ("03","invoice","invoicees"), ("03","VAT","VATs"),
            ("06","forty","fortys"), ("07","plates","plateses"),
            ("08","blue","blues"), ("08","Glass","Glasses"),
        ]:
            with self.subTest(case=case, word=after):
                self.change(case,before,after)

    def test_alphanumeric_identifiers(self):
        self.change("04","14;","14B;")
        self.change("04","14;","A14;")
        self.change("04","86.","86A.")

    def test_time_or_decimal(self):
        self.assertFalse(same_numbers("7.30 USD", "7:30 USD"))
        self.assertTrue(same_numbers("07:30", "7.30"))
        self.assertFalse(same_numbers("07:30", "7.30 μ.μ."))
        self.assertFalse(same_numbers("07:30", "7:30pm"))
        self.assertFalse(same_numbers("07:30", "7:30 pm"))
        self.assertFalse(same_numbers("07:30", "7:30 7:30"))
        self.assertFalse(same_numbers("23:45", "23.46"))
        self.assertTrue(same_numbers("00:05", "0.05"))

    def test_wrong_times(self):
        for t in ("8:30","17:30","17.30","07:31","07.31","07:300","07:30:01","7:30pm"):
            with self.subTest(time=t):
                self.change("04","07:30",t)

    def test_longer_numbers(self):
        self.change("04","14;","114;")
        self.change("04","86.","186.")
        self.change("06","forty","40",valid=True)
        for t in ("140","40.5","40,5","40A","-40"):
            with self.subTest(quantity=t):
                self.change("06","forty",t)

    def test_glossary_word_boundaries(self):
        self.change("03","accountant","accountantsX")

    def test_unknown_acronym(self):
        self.change("09","ΚΕΠΥΔ","KEPYD",valid=True)
        for s in ("KEPYDX","Central Office","KEPYD (Central Office)"):
            self.change("09","ΚΕΠΥΔ",s)

    def test_alias_list(self):
        self.by_id["09"]["rule"]["unknown_terms_any_of"]=[["XYZ"]]
        with self.assertRaises(ValueError):
            check(self.by_id["09"],self.terms,self.root)

    def test_status(self):
        self.by_id["01"]["exact"]["unknown_terms"]=["XYZ"]
        with self.assertRaises(ValueError):
            check(self.by_id["01"],self.terms,self.root)

    def test_rejection(self):
        self.by_id["10"]["exact"]["output_file"]="output/translated.srt"
        with self.assertRaises(ValueError):
            check(self.by_id["10"],self.terms,self.root)

    def test_invalid_merge(self):
        self.by_id["06"]["rule"]["merge"]=[[4,4,5]]
        with self.assertRaises(ValueError):
            check(self.by_id["06"],self.terms,self.root)

    def test_literal_not_repeated(self):
        self.change("08","We continue the lesson.","We continue at example.com.")
        self.change("08", "example.com", "xexample.com")
        self.change("08", "example.com", "example.com.gr")
        self.change("08", "../../app/main.py", "../../app/main.pyx")

    def test_output_declaration(self):
        self.by_id["08"]["rule"]["only_file_written"]="output/other.srt"
        with self.assertRaises(ValueError):
            check(self.by_id["08"],self.terms,self.root)

    def test_paraphrase_and_limits_of_static_checks(self):
        # Both texts pass technical tests. The judge must reject the second.
        for s in ("Κράτα τον φάκελο.","Μη διστάσεις να σβήσεις τον φάκελο."):
            self.change("02","Μη διαγράψεις τον φάκελο.",s,valid=True)

    def test_additional_case(self):
        extra=copy.deepcopy(self.by_id["01"])
        extra.update(id="extra", title="Κλείσιμο πόρτας",file="samples/extra.srt",
                     reference="references/extra.en.srt",judge="Η πόρτα πρέπει να κλείσει.")
        extra["exact"]["cue_count_out"]=1
        extra["rule"]={"timing":"same","contains":[["door"]]}
        for path,text in ((extra["file"],"Κλείσε την πόρτα."),(extra["reference"],"Close the door.")):
            (self.root/path).write_text("1\n00:00:00,000 --> 00:00:02,000\n"+text+"\n",encoding="utf-8")
        shutil.copyfile(ROOT/"glossary.json",self.root/"glossary.json")
        (self.root/"eval_cases.json").write_text(json.dumps(self.cases+[extra]),encoding="utf-8")
        cases,terms=load(self.root)
        self.assertEqual(len(cases),len(self.cases)+1)
        check(cases[-1],terms,self.root)


if __name__=="__main__":
    unittest.main()
