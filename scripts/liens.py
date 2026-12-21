#!/usr/bin/env python3
"""Contrôle hebdomadaire des liens sources (lancé le lundi par GitHub Actions).
Un lien mort (404, 410, domaine disparu) est remplacé par sa copie archivée sur archive.org s'il en existe une ;
sinon il est signalé dans travail/alertes.txt. Les refus anti-robots (401, 403, 429) ne comptent pas comme morts."""
import json, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request
ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT/"src/data"
UA = {"User-Agent": "Mozilla/5.0 (compatible; PolypolitiqueLiens/1.0)"}

def etat(url):
    for methode in ("HEAD", "GET"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA, method=methode), timeout=20) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if methode == "HEAD" and e.code in (403, 405, 501): continue
            return e.code
        except Exception:
            if methode == "HEAD": continue
            return 0                      # domaine disparu, délai dépassé
    return 0

def archive(url):
    try:
        q = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="")
        with urllib.request.urlopen(urllib.request.Request(q, headers=UA), timeout=30) as r:
            s = json.load(r).get("archived_snapshots", {}).get("closest", {})
        return s["url"].replace("http://", "https://", 1) if s.get("available") else None
    except Exception:
        return None

def main():
    fichiers = {f: f.read_text(encoding="utf-8") for f in sorted(D.glob("*.json"))}
    urls = sorted({u for t in fichiers.values() for u in re.findall(r'https?://[^"\s\\]+', t)
                   if "web.archive.org" not in u and "wikimedia.org" not in u})
    print(f"{len(urls)} liens à contrôler")
    morts = []
    for u in urls:
        code = etat(u); time.sleep(0.5)
        if code in (404, 410) or code == 0:
            morts.append((u, code))
    # Garde-fou : trop de liens morts d'un coup = problème réseau probable, on ne touche à rien
    if len(morts) > max(10, len(urls) // 5):
        sys.exit(f"{len(morts)} liens morts d'un coup (problème réseau ?) : rien n'est modifié")
    remplaces, perdus = {}, []
    for u, code in morts:
        a = archive(u); time.sleep(1)
        if a: remplaces[u] = a
        else: perdus.append(f"Lien mort sans archive ({code or 'injoignable'}) : {u}")
    for f, t in fichiers.items():
        n = t
        for u, a in remplaces.items(): n = n.replace(f'"{u}"', f'"{a}"')
        if n != t: f.write_text(n, encoding="utf-8")
    print(f"{len(morts)} liens morts : {len(remplaces)} remplacés par leur archive, {len(perdus)} sans archive")
    if perdus:
        T = ROOT/"travail"; T.mkdir(exist_ok=True)
        with open(T/"alertes.txt", "a", encoding="utf-8") as fh: fh.write("\n".join(perdus) + "\n")

if __name__ == "__main__":
    main()
