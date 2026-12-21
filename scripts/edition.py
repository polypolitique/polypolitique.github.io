#!/usr/bin/env python3
"""Édition du jour : à partir de travail/articles.json, Claude rédige des faits sourcés par candidat,
un 2e passage de Claude les vérifie, le code applique les garde-fous, puis on écrit src/data/.
Rien n'est écrit si une étape échoue : le site garde l'édition précédente.
Usage : python3 scripts/edition.py            (appelle l'API Claude ; ANTHROPIC_API_KEY requis)
        python3 scripts/edition.py --essai F  (rejoue des réponses enregistrées, sans API, pour les tests)"""
import datetime as dt, json, pathlib, re, sys, time, unicodedata
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT/"src/data"; W = ROOT/"travail"
CFG = json.loads((ROOT/"scripts/config.json").read_text(encoding="utf-8"))
PARIS = ZoneInfo("Europe/Paris")
MOIS = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"]
MOIS_C = ["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."]
JOURS = ["lundi","mardi","mercredi","jeudi","vendredi","samedi","dimanche"]
RIEN = "Rien de nouveau aujourd'hui dans les médias suivis."

def load(n): return json.loads((D/f"{n}.json").read_text(encoding="utf-8"))
def save(n, v): (D/f"{n}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
def fd(iso):
    d = dt.datetime.fromisoformat(iso).astimezone(PARIS); return f"{d.day} {MOIS_C[d.month-1]}"
def norm(t):
    t = unicodedata.normalize("NFKC", t or "").lower()
    t = t.replace("’", "'").replace("«", "").replace("»", "").replace("“", "").replace("”", "").replace('"', "")
    return re.sub(r"\s+", " ", t).strip()

# ---------- Appels à Claude (par lots « batch » : moitié prix) ----------
SCHEMA_FAITS = {"type": "object", "additionalProperties": False, "required": ["faits", "titres", "agenda"], "properties": {
    "agenda": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["quand", "canal", "desc", "sources"], "properties": {
            "quand": {"type": "string"}, "canal": {"type": "string"}, "desc": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "string"}}}}},
    "faits": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["texte", "court", "sources"], "properties": {
            "texte": {"type": "string"}, "court": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "string"}}}}},
    "titres": {"type": "array", "items": {"type": "string"}}}}
SCHEMA_VERIF = {"type": "object", "additionalProperties": False, "required": ["verdicts"], "properties": {
    "verdicts": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["id", "confirme", "raison"], "properties": {
            "id": {"type": "string"}, "confirme": {"type": "boolean"}, "raison": {"type": "string"}}}}}}
SCHEMA_UNE = {"type": "object", "additionalProperties": False, "required": ["titre", "chapeau", "chapeau_expert", "bouge"], "properties": {
    "titre": {"type": "string"}, "chapeau": {"type": "string"}, "chapeau_expert": {"type": "string"},
    "bouge": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["fait", "pourquoi", "pourquoi_expert"], "properties": {
            "fait": {"type": "string"}, "pourquoi": {"type": "string"}, "pourquoi_expert": {"type": "string"}}}}}}

REGLES = """Tu travailles pour Polypolitique, site d'information neutre sur la présidentielle 2027.
Règles absolues :
- N'utilise QUE les articles fournis. Aucune connaissance extérieure, aucune supposition.
- Uniquement des faits établis : qui a dit ou fait quoi, et quand. Pas d'interprétation, pas de pronostic.
- Pas de conditionnel, sous aucune forme (« pourrait », « ferait », « obtiendrait »…) : écris au présent ou au passé composé. Pas de rumeur, pas de « selon nos informations ».
- Pas de résultats de sondages : le site les affiche déjà à partir des données officielles.
- Chaque fait porte sur le candidat lui-même (ce qu'il a dit, fait, annoncé, ou ce qui lui arrive), pas sur une autre personne : commence la phrase par son nom.
- Ton strictement neutre : aucun adjectif de jugement, aucun mot comme « scandale », « polémique », « fustige », « tacle ».
- Une citation entre guillemets « » doit être recopiée mot pour mot depuis un article.
- Sujets judiciaires : donne le statut exact (mis en examen n'est pas condamné ; un appel est suspensif).
- Français simple, phrases courtes, compréhensible par un lycéen."""

def appel_lots(requetes, essai=None):
    """requetes : {custom_id: (system, user, schema, modele)} -> {custom_id: dict ou None}"""
    if essai is not None:
        return {k: essai.get(k) for k in requetes}
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    client = anthropic.Anthropic()
    reqs = [Request(custom_id=k, params=MessageCreateParamsNonStreaming(
                model=mod, max_tokens=16000, system=sys_, output_config={"effort": CFG["effort"],
                "format": {"type": "json_schema", "schema": sch}},
                messages=[{"role": "user", "content": usr}]))
            for k, (sys_, usr, sch, mod) in requetes.items()]
    lot = client.messages.batches.create(requests=reqs)
    debut = time.time()
    while True:
        b = client.messages.batches.retrieve(lot.id)
        if b.processing_status == "ended": break
        if time.time() - debut > 50*60:
            client.messages.batches.cancel(lot.id); sys.exit("Lot Claude trop long (50 min) : édition annulée.")
        time.sleep(30)
    res = {}
    for r in client.messages.batches.results(lot.id):
        res[r.custom_id] = None
        if r.result.type != "succeeded": continue
        msg = r.result.message
        if msg.stop_reason != "end_turn": continue      # refus, coupure : on écarte
        txt = next((bl.text for bl in msg.content if bl.type == "text"), "")
        try: res[r.custom_id] = json.loads(txt)
        except json.JSONDecodeError: pass
    return res

def bloc_articles(arts):
    out = []
    for a in arts:
        corps = a["texte"] if a["lisible"] else "(article payant ou illisible : seul le chapeau est disponible)"
        out.append(f"<article id=\"{a['id']}\" media=\"{a['media']}\" date=\"{a['date'][:16]}\">\n"
                   f"Titre : {a['titre']}\nChapeau : {a['chapo']}\nTexte : {corps}\n</article>")
    return "\n\n".join(out)

# ---------- Garde-fous codés (ne dépendent pas de l'IA) ----------
NON_CONDITIONNELS = {"trait", "portrait", "attrait", "retrait", "extrait", "abstrait", "distrait", "soustrait", "parait", "paraît"}
def conditionnel(lt):
    """Repère le conditionnel (« ferait », « obtiendraient »…), interdit dans les faits publiés."""
    return any(m not in NON_CONDITIONNELS for m in re.findall(r"\b\w+r(?:ait|aient)\b", lt))

def sujet_ok(texte, nom):
    """Le fait doit parler du candidat : son nom (ou « Il »/« Elle ») apparaît dans les premiers mots."""
    debut = norm(texte).lower()[:60]
    return norm(nom.split(" ", 1)[-1]).lower() in debut or debut.startswith(("il ", "elle "))

def controle_fait(f, arts_par_id, mes_ids, nom=None):
    """Renvoie la raison du rejet, ou None si le fait passe."""
    t, court = f["texte"].strip(), f["court"].strip()
    if not (20 <= len(t) <= 240) or not (8 <= len(court) <= 110): return "longueur"
    if nom and not sujet_ok(t, nom): return "le fait ne porte pas sur le candidat"
    src = [s for s in dict.fromkeys(f["sources"]) if s in mes_ids]
    if len(src) != len(set(f["sources"])): return "source inconnue"
    medias = {arts_par_id[s]["media"] for s in src}
    lt = norm(t + " " + court)
    judiciaire = any(m in lt for m in CFG["termes_judiciaires"])
    if len(medias) < (3 if judiciaire else 2): return f"{len(medias)} média(s) seulement" + (" (sujet judiciaire)" if judiciaire else "")
    if not any(arts_par_id[s]["lisible"] for s in src): return "aucune source lisible en entier"
    if any(m in lt for m in CFG["mots_interdits"]): return "mot interdit"
    if conditionnel(lt): return "conditionnel"
    if re.search(r"\b(sondage|intentions? de vote)", lt): return "résultat de sondage (déjà affiché par les données officielles)"
    corpus = " ".join(norm(arts_par_id[s]["titre"] + " " + arts_par_id[s]["chapo"] + " " + arts_par_id[s]["texte"]) for s in src)
    for c in re.findall(r"«\s*([^»]{4,})\s*»", t + " " + court):
        if norm(c) not in corpus: return "citation introuvable mot pour mot"
    return None

def controle_agenda(g, arts_par_id, mes_ids):
    try: quand = dt.datetime.fromisoformat(g["quand"]).replace(tzinfo=PARIS)
    except ValueError: return "date illisible"
    if not dt.datetime.now(PARIS) < quand < dt.datetime.now(PARIS) + dt.timedelta(days=30): return "date hors fenêtre"
    if not (3 <= len(g["canal"]) <= 40 and 8 <= len(g["desc"]) <= 120): return "longueur"
    src = [x for x in dict.fromkeys(g["sources"]) if x in mes_ids]
    if len(src) != len(set(g["sources"])): return "source inconnue"
    if len({arts_par_id[x]["media"] for x in src}) < 2: return "une seule source"
    if any(m in norm(g["desc"]) for m in CFG["mots_interdits"]): return "mot interdit"
    return None

def maj_agenda(rdv, par_id):
    """Ajoute les rendez-vous vérifiés (2 médias) et range ceux qui sont passés."""
    AG = load("ag"); maintenant = dt.datetime.now(PARIS).strftime("%Y-%m-%dT%H:%M")
    connus = {(a[0], a[1], a[2]) for a in AG["next"] + AG["past"]}
    for cid, lst in rdv.items():
        for g in lst:
            cle = (g["quand"], cid, g["canal"])
            if cle in connus: continue
            connus.add(cle)
            AG["next"].append([g["quand"], cid, g["canal"], g["desc"], [par_id[s]["url"] for s in dict.fromkeys(g["sources"])][:3]])
    fin = lambda a: a[0] if "T" in a[0] else a[0] + "T23:59"     # une date sans heure vaut toute la journée
    passes = [a for a in AG["next"] if fin(a) < maintenant]
    AG["next"] = sorted([a for a in AG["next"] if fin(a) >= maintenant])
    AG["past"] = sorted(passes + AG["past"], reverse=True)[:60]
    save("ag", AG)
    # « Dernière apparition média » de chaque fiche, tirée de l'agenda
    X = load("x"); C = load("c")
    for c in C:
        p = [a for a in AG["past"] if c["id"] in a[1].split(",")]
        if p:
            d = dt.date.fromisoformat(p[0][0][:10])
            desc = p[0][3] if len(p[0][3]) <= 80 else p[0][3][:80].rsplit(" ", 1)[0] + "…"
            X[c["id"]]["md"] = f"{p[0][2]}, {desc} · {d.day} {MOIS_C[d.month-1]}"
    save("x", X)

def controle_texte(t, maxi):
    lt = norm(t)
    return bool(t.strip()) and len(t) <= maxi and not any(m in lt for m in CFG["mots_interdits"]) \
        and not conditionnel(lt)

# ---------- Programme principal ----------
def main():
    if "--ranger-agenda" in sys.argv:          # jour sans collecte : on range seulement les rendez-vous passés
        maj_agenda({}, {}); return
    essai = None
    if "--essai" in sys.argv:
        essai = json.loads(pathlib.Path(sys.argv[sys.argv.index("--essai")+1]).read_text(encoding="utf-8"))
    A = json.loads((W/"articles.json").read_text(encoding="utf-8"))
    arts = A["articles"]; par_id = {a["id"]: a for a in arts}
    C = load("c"); X = load("x"); LV = load("lv"); ED = load("ed")
    noms = {c["id"]: c["n"] for c in C}
    mod_r, mod_v = CFG.get("modele_redaction", CFG["modele"]), CFG.get("modele_verification", CFG["modele"])
    journal = {"rejets": [], "verif": []}

    # 1. Rédaction des faits, candidat par candidat
    mes = {cid: [a for a in arts if cid in a["candidats"]] for cid in noms}
    req = {}
    for cid, lst in mes.items():
        if not lst: continue
        req[f"faits-{cid}"] = (REGLES, f"""Candidat : {noms[cid]}.
Voici les articles des dernières 48 heures qui le citent.

{bloc_articles(lst)}

Tâche : extrais au plus 3 faits importants sur {noms[cid]} pour sa campagne présidentielle.
Chaque fait doit être rapporté par AU MOINS DEUX articles de médias différents (3 pour un sujet judiciaire) : indique leurs id dans « sources ».
« texte » : une phrase complète (240 caractères au plus). « court » : la même idée en 100 caractères au plus.
Si aucun fait n'est confirmé par deux médias, renvoie une liste vide.
« titres » : les id des 3 articles les plus utiles sur ce candidat, de médias différents si possible.
« agenda » : ses prochaines apparitions annoncées (émission, interview, meeting, déplacement) dans les 30 jours,
seulement si la date ET l'heure sont données par AU MOINS DEUX articles de médias différents.
« quand » au format AAAA-MM-JJTHH:MM (heure de Paris), « canal » = chaîne, radio ou « Réunion publique », « Déplacement »,
« desc » = 120 caractères au plus. Aujourd'hui : {dt.datetime.now(PARIS).date().isoformat()}. Sinon, liste vide.""", SCHEMA_FAITS, mod_r)
    R1 = appel_lots(req, essai)

    # 2. Garde-fous codés, puis vérification par un second passage de Claude
    retenus, req = {}, {}
    for cid in noms:
        out = R1.get(f"faits-{cid}") or {"faits": [], "titres": []}
        ids = {a["id"] for a in mes[cid]}; ok = []
        for i, f in enumerate(out["faits"][:3]):
            raison = controle_fait(f, par_id, ids, noms[cid])
            if raison: journal["rejets"].append([cid, f["texte"], raison]); continue
            f["id"] = f"{cid}-{i}"; ok.append(f)
        retenus[cid] = (ok, [t for t in out["titres"] if t in ids][:3])
        for j, g in enumerate(out.get("agenda", [])[:4]):
            raison = controle_agenda(g, par_id, ids)
            if raison: journal["rejets"].append([cid, "agenda : " + g["desc"], raison]); continue
            ok.append({"id": f"{cid}-ag{j}", "texte": f"Le {g['quand'].replace('T', ' à ')}, {noms[cid]} : {g['canal']}, {g['desc']}",
                       "court": g["desc"], "sources": g["sources"], "agenda": g})
        if ok:
            srcs = list(dict.fromkeys(s for f in ok for s in f["sources"]))
            req[f"verif-{cid}"] = ("Tu es vérificateur de faits, exigeant et indépendant. Tu ne fais confiance qu'aux articles fournis.",
                f"""Articles :

{bloc_articles([par_id[s] for s in srcs])}

Faits proposés sur {noms[cid]} :
""" + "\n".join(f"- id {f['id']} : {f['texte']} (court : {f['court']}) [sources : {', '.join(f['sources'])}]" for f in ok) + """

Pour chaque fait : « confirme » vaut true seulement si le texte ET la version courte sont entièrement et exactement
soutenus par au moins deux des sources indiquées (dates, chiffres, noms, statut judiciaire, citations).
Au moindre doute, mets false et explique en une phrase.""", SCHEMA_VERIF, mod_v)
    R2 = appel_lots(req, essai)

    verifies, rdv = {}, {}
    for cid, (ok, titres) in retenus.items():
        v = R2.get(f"verif-{cid}") or {"verdicts": []}
        bons = {x["id"] for x in v["verdicts"] if x["confirme"]}
        for x in v["verdicts"]:
            if not x["confirme"]: journal["verif"].append([cid, x["id"], x["raison"]])
        bons_ok = [f for f in ok if f["id"] in bons]
        rdv[cid] = [f["agenda"] for f in bons_ok if "agenda" in f]
        verifies[cid] = ([f for f in bons_ok if "agenda" not in f], titres)

    # 3. Fiches candidats (seuls les faits vérifiés sont publiés)
    aujourdhui = dt.datetime.now(PARIS).date()
    for c in C:
        faits, titres = verifies[c["id"]]
        x = X[c["id"]]
        if faits:
            c["s"] = " ".join(f["texte"] for f in faits[:2]); x["k"] = faits[0]["court"]; x["kd"] = aujourdhui.isoformat()
        elif x.get("kd") and (aujourdhui - dt.date.fromisoformat(x["kd"])).days <= 3 \
                and not conditionnel(norm(c["s"] + " " + x.get("k", ""))) \
                and not re.search(r"\b(sondage|intentions? de vote)", norm(c["s"] + " " + x.get("k", ""))) \
                and sujet_ok(c["s"], c["n"]):
            pass    # pas de fait nouveau : on garde ceux des 3 derniers jours (la date de mise à jour reste affichée)
        else:
            c["s"] = RIEN; x["k"] = "Rien de nouveau aujourd'hui."; x.pop("kd", None)
        if titres:
            c["a"] = [[par_id[t]["titre"], par_id[t]["media"], fd(par_id[t]["date"]), par_id[t]["url"]] for t in titres]
        # sinon on garde les titres précédents (ils restent datés et sourcés)

    # 4. La une : titre, chapeau et « Ce qui a bougé », à partir des seuls faits vérifiés
    tous = [(cid, f) for cid in noms for f in verifies[cid][0]]
    sond = " ; ".join(f"{c['n']} {c['v']} % ({'+' if c['v']-c['pv']>0 else ''}{c['v']-c['pv']:g})" for c in sorted(C, key=lambda c: -c["v"]))
    une = None
    if tous:
        liste = "\n".join(f"- [{f['id']}] {noms[cid]} : {f['texte']}" for cid, f in tous)
        R3 = appel_lots({"une": (REGLES, f"""Faits vérifiés du jour :
{liste}

Dernier sondage (1er tour) : {sond}

Rédige :
- « titre » : le titre du jour, 60 caractères au plus, factuel, sans point final, qui nomme au moins un candidat suivi et ne favorise aucun candidat.
- « chapeau » : 2 phrases simples (300 caractères au plus) pour un lecteur qui découvre la politique.
- « chapeau_expert » : 2 phrases (300 caractères au plus) pour un lecteur averti.
- « bouge » : de 3 à 5 faits parmi la liste, recopiés exactement dans « fait » (texte du fait, sans l'id), chacun avec
  « pourquoi » (pourquoi c'est important, 200 caractères au plus, pour un débutant) et « pourquoi_expert » (200 caractères au plus).
N'écris rien qui ne découle pas directement des faits ou du sondage ci-dessus.""", SCHEMA_UNE, mod_r)}, essai)
        une = R3.get("une")
    if une:
        R4 = appel_lots({"verif-une": ("Tu es vérificateur de faits, exigeant et indépendant.",
            f"""Faits vérifiés :\n{chr(10).join('- ' + f['texte'] for _, f in tous)}\nDernier sondage : {sond}\n
Textes à vérifier :
- id titre : {une['titre']}
- id chapeau : {une['chapeau']}
- id chapeau_expert : {une['chapeau_expert']}
""" + "\n".join(f"- id bouge-{i} : {b['pourquoi']} / {b['pourquoi_expert']}" for i, b in enumerate(une["bouge"])) + """

Pour chaque id : « confirme » = true seulement si le texte découle entièrement des faits et du sondage ci-dessus,
reste neutre et n'ajoute aucune information extérieure.""", SCHEMA_VERIF, mod_v)}, essai)
        ok_ids = {x["id"] for x in (R4.get("verif-une") or {"verdicts": []})["verdicts"] if x["confirme"]}
    else:
        ok_ids = set()

    maintenant = dt.datetime.now(PARIS)
    jour = f"{JOURS[maintenant.weekday()]} {maintenant.day} {MOIS[maintenant.month-1]} {maintenant.year}"
    tete = sorted(C, key=lambda c: -c["v"])
    titre_secours = "Présidentielle 2027 : l'essentiel du jour"
    lead_secours = (f"La présidentielle aura lieu au printemps 2027. Dans le dernier [[sondage|sondage]], {tete[0]['n']} est en tête "
                    f"({tete[0]['v']} %), devant {tete[1]['n']} ({tete[1]['v']} %) et {tete[2]['n']} ({tete[2]['v']} %).")
    cite_candidat = lambda t: any(norm(c["n"].split(" ", 1)[-1]).lower() in norm(t).lower() for c in C)   # le titre et le chapeau parlent des candidats suivis
    ED["titre"] = une["titre"].strip().rstrip(".") if une and "titre" in ok_ids and controle_texte(une["titre"], 60) and cite_candidat(une["titre"]) else titre_secours
    LV["lead"]["d"] = une["chapeau"] if une and "chapeau" in ok_ids and controle_texte(une["chapeau"], 300) else lead_secours
    LV["lead"]["e"] = une["chapeau_expert"] if une and "chapeau_expert" in ok_ids and controle_texte(une["chapeau_expert"], 300) else LV["lead"]["d"]
    textes = {f["texte"]: (cid, f) for cid, f in tous}
    CH = []
    for i, b in enumerate((une or {}).get("bouge", [])[:5]):
        if b["fait"] not in textes: continue                     # doit être un fait vérifié, mot pour mot
        cid, f = textes[b["fait"]]
        ok = f"bouge-{i}" in ok_ids and controle_texte(b["pourquoi"], 200) and controle_texte(b["pourquoi_expert"], 200)
        dmax = max(par_id[s]["date"] for s in f["sources"])
        CH.append([fd(dmax), f["texte"], cid, b["pourquoi"] if ok else "", b["pourquoi_expert"] if ok else ""])
    # On complète avec les entrées précédentes (datées), sans doublon, 5 au plus
    deja = {x[1] for x in CH}
    LV["CH"] = (CH + [x for x in LV.get("CH", []) if x[1] not in deja])[:5]
    ED["jour"] = jour
    ED["maj"] = f"{jour} à {maintenant.hour} h {maintenant.minute:02d}"

    # 5. Contrôle final d'équilibre, puis écriture
    longs = [len(c["s"]) for c in C]
    if max(longs) > 520: sys.exit("Résumé trop long : édition annulée.")
    save("c", C); save("x", X); save("lv", LV); save("ed", ED)
    U = load("upd"); U["candidats"] = U["actus"] = f"{maintenant.day} {MOIS_C[maintenant.month-1]} {maintenant.year}"; save("upd", U)
    maj_agenda(rdv, par_id)
    (W/"journal-edition.json").write_text(json.dumps(journal, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Édition du {jour} : {len(tous)} faits vérifiés publiés, {len(journal['rejets'])} rejetés par le code, "
          f"{len(journal['verif'])} rejetés par la vérification. Titre : {ED['titre']}")

if __name__ == "__main__":
    main()
