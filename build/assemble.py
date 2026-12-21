#!/usr/bin/env python3
"""Assemble index.html (aperçu, source du build) à partir de src/template.html + src/data/*.json.
Les données vivent dans src/data/ : c'est là que l'automatisation écrit.
Usage : python3 build/assemble.py"""
import json, re, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
tpl = (ROOT/"src/template.html").read_text(encoding="utf-8")
def rep(m):
    f = ROOT/"src/data"/(m.group(1).lower()+".json")
    v = json.loads(f.read_text(encoding="utf-8"))
    return json.dumps(v, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
import html
ED = json.loads((ROOT/"src/data/ed.json").read_text(encoding="utf-8"))
tpl, m = re.subn(r"__ED_([a-z_]+)__", lambda k: html.escape(ED[k.group(1)], quote=True), tpl)
out, n = re.subn(r"__DATA_([A-Z]+)__", rep, tpl)
if n != 16: sys.exit(f"attendu 16 blocs de données, trouvé {n}")
(ROOT/"index.html").write_text(out, encoding="utf-8")
print("index.html assemblé,", n, "blocs de données")
