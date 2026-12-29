"""Guard the offline app's language boundary with no browser dependency."""
import ast
from collections import Counter
from html.parser import HTMLParser
import json
import re
import unittest

import texview as tv


class Chrome(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels=[]
        self.ids=[]
        self.switches=0

    def handle_starttag(self,tag,attrs):
        for name,value in attrs:
            if name in ("title","placeholder","aria-label","alt") and value:
                self.handle_data(value)
            if name=="id":
                self.ids.append(value)
            if name=="data-language-switch":
                self.switches+=1

    def handle_data(self,text):
        if re.search(r"[\u4e00-\u9fff]",text):
            self.labels.append(text.strip())


class LocalizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=(tv.STATIC/"language.js").read_text()
        lines=re.findall(r'^  ("(?:[^"\\]|\\.)*"):\s*("(?:[^"\\]|\\.)*"),$',source,re.M)
        cls.keys=[json.loads(k) for k,_ in lines]
        cls.table={json.loads(k):json.loads(v) for k,v in lines}

    def test_chrome_is_translated_once(self):
        self.assertFalse([k for k,n in Counter(self.keys).items() if n>1])
        for file,n in (("library.html",2),("index.html",1)):
            dom=Chrome()
            dom.feed((tv.STATIC/file).read_text())
            self.assertEqual(dom.switches,n,file)
            self.assertEqual(len(set(dom.ids)),len(dom.ids),file)
            self.assertFalse(set(dom.labels)-self.table.keys(),file)
            self.assertIn("modal",dom.ids)

    def test_translated_javascript_literals(self):
        for file in tv.STATIC.glob("*.js"):
            labels=re.findall(r'\bT\(("(?:[^"\\]|\\.)*")\)',file.read_text())
            self.assertFalse({json.loads(k) for k in labels}-self.table.keys(),file)

    def test_static_api_errors_are_translated(self):
        sources = [tv.HERE / "texview.py", *(tv.HERE / "texview_core").glob("*.py")]
        errors = {
            node.args[1].value
            for source in sources
            for node in ast.walk(ast.parse(source.read_text()))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "Problem" and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
        }
        self.assertTrue(errors, "Check the actual server modules for API messages")
        self.assertFalse(errors-self.table.keys())
        self.assertTrue(all(self.table[k] for k in errors))


if __name__=="__main__":
    unittest.main()
