#!/usr/bin/env python3
"""Collecte des actus du jour : flux RSS de la liste blanche -> articles qui citent un candidat
-> texte complet de chaque article (quand il est lisible).
Écrit travail/articles.json (non publié). Ne publie rien.
Dépendances : feedparser, trafilatura (voir requirements.txt)."""
import datetime as dt, hashlib, json, pathlib, re, sys, time, html
import feedparser, trafilatura

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT/"scripts/config.json").read_text(encoding="utf-8"))
OUT = ROOT/"travail"; OUT.mkdir(exist_ok=True)
UA = "Mozilla/5.0 (compatible; PolypolitiqueBot/1.0; +https://polypolitique.com/a-propos/)"
feedparser.USER_AGENT = UA

MOTIFS = {cid: re.compile(r"(?<![\wÀ-ÿ])(" + "|".join(re.escape(m) for m in v["motifs"]) + r")(?![\wÀ-ÿ])")
          for cid, v in CFG["candidats"].items()}

def propre(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()

def candidats_cites(texte):
    return [cid for cid, rx in MOTIFS.items() if rx.search(texte)]

def date_item(e):
    for k in ("published_parsed", "updated_parsed"):
        if e.get(k): return dt.datetime(*e[k][:6], tzinfo=dt.timezone.utc)
    return None

def main():
    maintenant = dt.datetime.now(dt.timezone.utc)
    limite = maintenant - dt.timedelta(hours=CFG["fenetre_heures"])
    journal, articles, vus = [], {}, set()
    for m in CFG["medias"]:
        for url in m["flux"]:
            try:
                f = feedparser.parse(url)
                n = len(f.entries)
                journal.append({"media": m["nom"], "flux": url, "items": n, "ok": n > 0})
            except Exception as ex:
                journal.append({"media": m["nom"], "flux": url, "items": 0, "ok": False, "erreur": str(ex)[:200]}); continue
            for e in f.entries:
                lien = (e.get("link") or "").split("#")[0]
                if not lien.startswith("https://") or lien in vus: continue
                d = date_item(e)
                if not d or d < limite or d > maintenant + dt.timedelta(hours=2): continue
                titre, chapo = propre(e.get("title")), propre(e.get("summary"))[:600]
                cites = candidats_cites(titre + " " + chapo)
                if not cites: continue
                vus.add(lien)
                aid = "A" + hashlib.sha1(lien.encode()).hexdigest()[:8]
                articles[aid] = {"id": aid, "media": m["nom"], "url": lien, "titre": titre, "chapo": chapo,
                                 "date": d.isoformat(), "candidats": cites, "texte": "", "lisible": False}
    # Texte complet (sans contourner aucun paywall : seulement ce que la page publique contient)
    for a in articles.values():
        try:
            page = trafilatura.fetch_url(a["url"])
            texte = trafilatura.extract(page, include_comments=False, include_tables=False, favor_precision=True) if page else ""
        except Exception:
            texte = ""
        texte = (texte or "").strip()
        a["texte"] = texte[:CFG["texte_max_caracteres"]]
        a["lisible"] = len(texte) >= CFG["texte_min_lisible"]
        # Un candidat cité seulement dans le texte complet compte aussi
        for cid in candidats_cites(texte):
            if cid not in a["candidats"]: a["candidats"].append(cid)
        time.sleep(0.5)  # politesse envers les sites
    # Au plus N articles par candidat, les plus récents, en variant les médias
    garde = set()
    for cid in CFG["candidats"]:
        lst = sorted((a for a in articles.values() if cid in a["candidats"]), key=lambda a: a["date"], reverse=True)
        lst.sort(key=lambda a: not a["lisible"])
        garde.update(a["id"] for a in lst[:CFG["max_articles_par_candidat"]])
    res = {"genere": maintenant.isoformat(), "journal_flux": journal,
           "articles": [articles[i] for i in sorted(garde, key=lambda i: articles[i]["date"], reverse=True)]}
    (OUT/"articles.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for j in journal if j["ok"])
    print(f"Flux lisibles : {ok}/{len(journal)} ; articles retenus : {len(res['articles'])} "
          f"(lisibles : {sum(a['lisible'] for a in res['articles'])})")
    for j in journal:
        if not j["ok"]: print(f"  flux muet : {j['media']} {j['flux']}")
    if ok < len(journal) // 2:
        sys.exit("Moins de la moitié des flux répondent : édition annulée, le site garde la version précédente.")

if __name__ == "__main__":
    main()
