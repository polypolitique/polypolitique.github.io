#!/usr/bin/env python3
"""Met à jour les sondages (h, inst, c.v/pv, du) depuis le CSV public Sondax (data.gouv.fr).
Ne touche qu'aux chiffres ; les textes d'analyse sont écrits par l'édition du jour.
Usage : python3 scripts/maj_sondages.py [chemin_csv]  (sans argument : téléchargement)"""
import csv, io, json, pathlib, sys, urllib.request, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT/"src/data"
URL = "https://sondax.fr/donnees/sondages-presidentielle-2027.csv"
DEBUT = "2026-02-27"          # début de la fenêtre affichée (courbes), fixé au premier sondage suivi
INSTITUTS_RECENTS_JOURS = 21  # « détail par institut » et duels : vagues des 3 dernières semaines
MOIS = ["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."]
def fd(iso):
    y, m, d = map(int, iso[:10].split("-")); return f"{d} {MOIS[m-1]}"
MOIS_L = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"]
def fdl(iso):
    y, m, d = map(int, iso[:10].split("-")); return f"{'1er' if d == 1 else d} {MOIS_L[m-1]}"
def load(n): return json.loads((D/f"{n}.json").read_text(encoding="utf-8"))
def save(n, v, compact=False):
    (D/f"{n}.json").write_text(json.dumps(v, ensure_ascii=False, indent=None if compact else 1, separators=(",", ":") if compact else None), encoding="utf-8")
def num(x):
    f = float(x); return int(f) if f.is_integer() else f

GEL = {"2027-04-10", "2027-04-11", "2027-04-17", "2027-04-18", "2027-05-01", "2027-05-02"}   # veilles et jours de vote (11 avril possible)

def main():
    if dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date().isoformat() in GEL:
        print("Veille ou jour de vote : aucun sondage ne peut être publié (loi du 19 juillet 1977, art. 11)."); return
    raw = open(sys.argv[1], encoding="utf-8").read() if len(sys.argv) > 1 else urllib.request.urlopen(URL, timeout=60).read().decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if len(rows) < 1000: sys.exit(f"CSV suspect ({len(rows)} lignes) : rien n'est modifié")
    C = load("c"); H = load("h"); ids = [c["id"] for c in C]
    # 1er tour, hypothèse principale
    old = {(cid, r[1], r[0]): r for cid in H for r in H[cid]}   # garde notices et commanditaires déjà trouvés
    NH = {cid: [] for cid in ids}
    for r in rows:
        if r["tour"] != "1" or r["configuration_principale"] != "1" or r["candidat_id"] not in NH or r["terrain_fin"] < DEBUT: continue
        k = (r["candidat_id"], r["institut"], r["terrain_fin"])
        prev = old.get(k)
        NH[r["candidat_id"]].append([r["terrain_fin"], r["institut"], num(r["score"]), r["terrain_debut"],
            int(r["echantillon"]) if r["echantillon"] else (prev[4] if prev else 0),
            prev[5] if prev else r["url_source"], prev[6] if prev else ""])
    for cid in NH: NH[cid].sort(key=lambda x: (x[0], x[1]))
    # Contrôle : on ne perd jamais un sondage déjà publié
    for cid in ids:
        lost = {(x[1], x[0]) for x in H.get(cid, [])} - {(x[1], x[0]) for x in NH[cid]}
        if lost: sys.exit(f"{cid} : sondages disparus du CSV {sorted(lost)[:3]} : rien n'est modifié")
    # Dernier sondage (toutes enquêtes confondues) et vague précédente du même institut
    last = max((x for cid in ids for x in NH[cid]), key=lambda x: (x[0], x[4]))
    li, ld = last[1], last[0]
    # Alerte (sans rien publier) : un candidat non suivi atteint 3 %, ou un candidat suivi passe sous 3 %
    noms_csv = {r["candidat_id"]: r.get("candidat") or r["candidat_id"] for r in rows}
    dernier = {r["candidat_id"]: float(r["score"]) for r in rows if r["tour"] == "1" and r["configuration_principale"] == "1"
               and r["institut"] == li and r["terrain_fin"] == ld}
    alertes = [f"{noms_csv[k]} atteint {v:g} % dans le dernier sondage ({li}, {fd(ld)}) : à ajouter au site ?" for k, v in dernier.items() if k not in ids and v >= 3]
    alertes += [f"{c['n']} tombe à {dernier[c['id']]:g} % ({li}, {fd(ld)}) : à retirer lors de la revue mensuelle ?" for c in C if c["id"] in dernier and dernier[c["id"]] < 3]
    T = ROOT/"travail"; T.mkdir(exist_ok=True)
    (T/"alertes.txt").unlink(missing_ok=True)
    if alertes: (T/"alertes.txt").write_text("\n".join(alertes) + "\n", encoding="utf-8"); print("ALERTE :\n" + "\n".join(alertes))
    for c in C:
        mine = [x for x in NH[c["id"]] if x[1] == li]
        cur = [x for x in mine if x[0] == ld]
        prv = [x for x in mine if x[0] < ld]
        if cur: c["v"] = cur[0][2]; c["pv"] = prv[-1][2] if prv else cur[0][2]
    # Détail par institut : dernière vague de chaque institut (moins de 30 jours)
    lim = (dt.date.fromisoformat(ld) - dt.timedelta(days=INSTITUTS_RECENTS_JOURS)).isoformat()
    INST = {}
    recent = {}
    for cid in ids:
        for x in NH[cid]:
            if x[0] >= lim: recent[x[1]] = max(recent.get(x[1], ""), x[0])
    top = set(sorted(recent, key=lambda i: recent[i], reverse=True)[:7])   # 7 colonnes au plus (lisible sur téléphone)
    for cid in ids:
        byi = {}
        for x in NH[cid]:
            if x[0] >= lim and x[1] in top: byi[x[1]] = x
        INST[cid] = [[i, x[0], x[2], str(x[4])] for i, x in sorted(byi.items(), key=lambda kv: kv[1][0], reverse=True)]
    # Second tour : dernier duel de chaque paire + vague précédente du même institut
    t2 = {}
    for r in rows:
        if r["tour"] != "2" or r["terrain_fin"] < DEBUT: continue
        t2.setdefault((r["sondage_id"], r["configuration"]), []).append(r)
    duels = {}
    for (sid, conf), rs in t2.items():
        if len(rs) != 2 or not all(r["candidat_id"] in ids for r in rs): continue
        x, y = sorted(rs, key=lambda r: ids.index(r["candidat_id"]))   # clé de paire stable, même en cas d'égalité
        duels.setdefault((x["candidat_id"], y["candidat_id"]), []).append((x["terrain_fin"], x["institut"], num(x["score"]), num(y["score"]), x["echantillon"], x["terrain_debut"]))
    DU = load("du"); nd = []
    for pair, lst in duels.items():
        lst.sort(); cur = lst[-1]
        if cur[0] < lim: continue
        prev = [x for x in lst[:-1] if x[1] == cur[1]]
        flip = cur[3] > cur[2]   # le candidat en tête est affiché à gauche
        A, B = (pair[1], pair[0]) if flip else pair
        sc = lambda t: (t[3], t[2]) if flip else (t[2], t[3])
        a1, b1 = sc(cur)
        nd.append([A, B, a1, b1, cur[1], fd(cur[0]), (lambda q: f"{q[0]}/{q[1]} le {fd(prev[-1][0])}")(sc(prev[-1])) if prev else "", cur[0]])   # 8e champ : date ISO (tri)
    lead = max(C, key=lambda c: c["v"])["id"]
    nd.sort(key=lambda d: (lead not in d[:2], d[2] - d[3]))   # duels du favori d'abord, du plus serré au plus net
    if nd: DU["d"] = nd
    # Textes d'explication des sondages : produits par le code (aucune IA), donc toujours exacts
    LV = load("lv")
    lastrow = next(x for cid in ids for x in NH[cid] if x[1] == li and x[0] == ld)
    prevd = max((x[0] for cid in ids for x in NH[cid] if x[1] == li and x[0] < ld), default=None)
    def per(deb, fin):
        a_, b_ = dt.date.fromisoformat(deb), dt.date.fromisoformat(fin)
        return f"{a_.day}-{b_.day} {MOIS[b_.month-1]}" if a_.month == b_.month else f"{fd(deb)}-{fd(fin)}"
    nb = lambda n: f"{int(n):,}".replace(",", "\u202f")
    LV["B"]["e"] = (f"Cours : dernière vague {li} ({per(lastrow[3], ld)}, n = {nb(lastrow[4])}, hypothèse principale)"
                    + (f", comparée à la vague du {fdl(prevd)}" if prevd else "") + "."
                    + f" Sous chaque nom, la fourchette des dernières vagues des {len(top)} instituts publiés depuis le {fdl(min(recent[i] for i in top))}.")
    # Références du dernier sondage, réutilisées partout sur le site (cartes à partager, fiches, pronostics)
    LV["DS"] = {"i": li, "per": per(lastrow[3], ld), "fin": fd(ld), "finl": fdl(ld), "an": ld[:4], "n": lastrow[4],
                "url": lastrow[5] or "", "com": lastrow[6] or "", "prev": fd(prevd) if prevd else "", "prevl": fdl(prevd) if prevd else ""}
    rng = {cid: [r[2] for r in INST[cid]] for cid in ids}   # dernière vague de chaque institut, comme le tableau
    larges = sorted((c for c in C if len(rng[c["id"]]) > 1), key=lambda c: -(max(rng[c["id"]]) - min(rng[c["id"]])))[:2]
    fr = lambda v: f"{v:g}".replace(".", ",")
    LV["INS"] = ("Écarts les plus larges entre instituts : " + " et ".join(
        f"{c['n']} ({fr(min(rng[c['id']]))} à {fr(max(rng[c['id']]))} %)" for c in larges) + ". "
        "Un écart entre instituts tient surtout à leurs méthodes : mieux vaut regarder la tendance de chacun.") if larges else ""
    srcs = list(dict.fromkeys((d[4], d[5]) for d in sorted(nd, key=lambda d: d[7], reverse=True)))
    DU["src"] = ", ".join(f"{i} ({j})" for i, j in srcs)
    LV["D"]["e"] = "Dernier duel publié pour chaque paire, sur les 3 dernières semaines : " + DU["src"] + ". Entre parenthèses, la vague précédente du même institut."
    # « Ce qui a bougé » : un nouveau sondage y entre automatiquement
    U0 = load("upd")
    if f"{li}, {fd(ld)}" not in U0.get("sondages", ""):
        mv = sorted(((c["v"] - c["pv"], c) for c in C if c["v"] != c["pv"]), key=lambda t: -abs(t[0]))
        if mv:
            up = [f"{c['n'].split(' ', 1)[1]} gagne {d:g} point{'s' if d > 1 else ''}" for d, c in mv if d > 0][:1]
            dn = [f"{c['n'].split(' ', 1)[1]} en perd {-d:g}" for d, c in mv if d < 0][:1]
            txt = f"Sondage {li} : " + ", ".join(up + dn) + "."
        else:
            txt = f"Sondage {li} : aucun candidat ne bouge par rapport à la vague précédente."
        why = "Un écart de 1 ou 2 points reste dans la [[marge d'erreur|marge]] : c'est une tendance à confirmer, pas un bouleversement."
        LV["CH"] = ([[fd(ld), txt, mv[0][1]["id"] if mv else "", why, LV["B"]["e"]]] + [x for x in LV.get("CH", []) if not x[1].startswith(f"Sondage {li} ")])[:5]
    save("lv", LV)
    U = load("upd"); today = dt.date.today()
    U["sondages"] = f"{today.day} {MOIS[today.month-1]} {today.year} (dernier sondage : {li}, {fd(ld)})"
    save("h", NH, compact=True); save("inst", INST); save("c", C); save("du", DU); save("upd", U)
    print(f"Sondages à jour : dernier = {li} {ld}, {sum(len(v) for v in NH.values())} points, {len(nd)} duels")
if __name__ == "__main__": main()
