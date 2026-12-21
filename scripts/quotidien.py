#!/usr/bin/env python3
"""Chef d'orchestre de la mise à jour quotidienne (lancé chaque matin par GitHub Actions).
Chaque étape est indépendante : si l'une échoue, ses données restent celles de la veille.
Le site n'est mis en ligne que si le contrôle final passe ; sinon la version en ligne ne bouge pas."""
import datetime as dt, json, pathlib, re, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = sys.executable
FIN = dt.date(2027, 5, 3)                       # lendemain du 2nd tour : le site devient une archive figée
GEL = {"2027-04-10", "2027-04-11", "2027-04-17", "2027-04-18", "2027-05-01", "2027-05-02"}
BASE = sys.argv[1] if len(sys.argv) > 1 else "https://polypolitique.github.io"

def etape(nom, *cmd):
    r = subprocess.run([PY, *cmd], cwd=ROOT, capture_output=True, text=True)
    print(f"== {nom} : {'OK' if r.returncode == 0 else 'ÉCHEC'}\n{r.stdout[-3000:]}{r.stderr[-3000:]}")
    return r.returncode == 0

def controle_site():
    site = ROOT/"site"; err = []
    pages = list(site.rglob("index.html"))
    if len(pages) < 25: err.append(f"{len(pages)} pages seulement")
    for p in pages:
        t = p.read_text(encoding="utf-8")
        if t.count("<h1") != 1: err.append(f"{p.relative_to(site)} : {t.count('<h1')} titres h1")
        if len(t) < 15000: err.append(f"{p.relative_to(site)} : page trop courte")
        if re.search(r"__(DATA|ED)_[A-Za-z]+__", t): err.append(f"{p.relative_to(site)} : donnée non remplacée")
    ED = json.loads((ROOT/"src/data/ed.json").read_text(encoding="utf-8"))
    if ED["titre"].replace("'", "&#x27;") not in (site/"index.html").read_text(encoding="utf-8") and ED["titre"] not in (site/"index.html").read_text(encoding="utf-8"):
        err.append("le titre du jour n'apparaît pas sur l'accueil")
    return err

def main():
    auj = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date()
    if auj >= FIN:
        print("Après le 2nd tour : le site est une archive, plus aucune mise à jour."); return 0
    gel = auj.isoformat() in GEL
    if gel:
        print("Veille ou jour de vote : aucune mise à jour (loi de 1977 sur les sondages)."); return 0
    etape("Sondages", "scripts/maj_sondages.py")
    if not (etape("Collecte des actus", "scripts/collecte.py") and etape("Édition du jour", "scripts/edition.py")):
        etape("Agenda (rangement seul)", "scripts/edition.py", "--ranger-agenda")   # les actus de la veille restent
    if not etape("Construction du site", "build/build.py", BASE): return 1
    err = controle_site()
    if err:
        print("Contrôle final ÉCHOUÉ, rien n'est mis en ligne :\n- " + "\n- ".join(err[:20])); return 1
    print("Contrôle final OK : le site peut être mis en ligne."); return 0

if __name__ == "__main__":
    sys.exit(main())
