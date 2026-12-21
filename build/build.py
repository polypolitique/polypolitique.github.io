#!/usr/bin/env python3
"""Génère le site statique pré-rendu de Polypolitique (assemble d'abord index.html depuis src/).
Usage : python3 build.py [BASE_URL]   (défaut : https://polypolitique.github.io)"""
import base64, io, json, os, re, shutil, subprocess, sys, time, html as H
from PIL import Image, ImageDraw, ImageFont
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC=os.path.join(ROOT,"index.html"); OUT=os.path.join(ROOT,"site")
BASE=(sys.argv[1] if len(sys.argv)>1 else "https://polypolitique.github.io").rstrip("/")
TODAY=time.strftime("%Y-%m-%d")
subprocess.run([sys.executable,os.path.join(ROOT,"build","assemble.py")],check=True)  # src/template.html + src/data -> index.html
s=open(SRC,encoding="utf-8").read()
shutil.rmtree(OUT,ignore_errors=True); os.makedirs(OUT+"/img")
# 1. mode chemins + adresse de base
s=s.replace('const PATHMODE=false,BASE="https://polypolitique.fr";',f'const PATHMODE=true,BASE="{BASE}";',1)
s=s.replace("https://polypolitique.fr",BASE)
s=s.replace("const PATHMODE_STRIP=false;","const PATHMODE_STRIP=true;",1)
# carte id d'élément -> page, pour les liens vers une autre page
PAGES=json.loads(s[s.find("const PAGES=")+12:s.find(";\n",s.find("const PAGES="))])
PGM={sid:k for k,v in PAGES.items() for sid in v["s"]};EID={}
for m in re.finditer(r'<section[^>]*\bid="([a-z]+)"[^>]*>(.*?)</section>',s[s.find('<main id="home"'):s.find('</main>')],re.S):
    if m.group(1) in PGM:
        EID[m.group(1)]=PGM[m.group(1)]
        for x in re.findall(r'\bid="([A-Za-z][\w-]*)"',m.group(2)): EID[x]=PGM[m.group(1)]
s=s.replace("const EID={};","const EID="+json.dumps(EID)+";",1)
# 2. photos -> fichiers WebP
i=s.find("const P=");j=s.find(";\n",i);P=json.loads(s[i+8:j])
for cid,p in P.items():
    m=re.match(r"data:image/\w+;base64,(.*)",p["src"])
    if not m: continue
    im=Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGB")
    im.save(f"{OUT}/img/{cid}.webp","WEBP",quality=82,method=6)
    p["src"]=f"/img/{cid}.webp"
s=s[:i]+"const P="+json.dumps(P,ensure_ascii=False)+s[j:]
THM=json.load(open(os.path.join(ROOT,"src","data","thm.json"),encoding="utf-8"))
# 3. logo, icônes, image de partage
def mark(sz):
    im=Image.new("RGBA",(sz,sz),(0,0,0,0));g=Image.new("RGB",(sz,sz))
    for y in range(sz):
        for x in range(0,sz,4):
            t=(x+y)/(2*sz);c=(int(0+(94-0)*t),int(113+(92-113)*t),int(227+(230-227)*t))
            g.paste(c,(x,y,x+4,y+1))
    msk=Image.new("L",(sz,sz),0);ImageDraw.Draw(msk).rounded_rectangle((0,0,sz-1,sz-1),radius=sz//4,fill=255)
    im.paste(g,(0,0),msk);d=ImageDraw.Draw(im);u=sz/32
    for x,y,h,a in((7,16,9,178),(14,7,18,255),(21,12,13,217)):
        d.rounded_rectangle((x*u,y*u,(x+4)*u,(y+h)*u),radius=2*u,fill=(255,255,255,a))
    return im
mark(512).save(f"{OUT}/logo.png");mark(180).save(f"{OUT}/apple-touch-icon.png");mark(48).save(f"{OUT}/favicon.png")
F="/usr/share/fonts/opentype/inter/Inter-Bold.otf";F2="/usr/share/fonts/opentype/inter/Inter-Medium.otf"
og=Image.new("RGB",(1200,630),(245,245,247));d=ImageDraw.Draw(og)
og.paste(mark(96),(80,70),mark(96))
d.text((196,82),"Poly",font=ImageFont.truetype(F,64),fill=(0,113,227));w=d.textlength("Poly",font=ImageFont.truetype(F,64))
d.text((196+w,82),"politique",font=ImageFont.truetype(F,64),fill=(29,29,31))
d.text((80,210),"Présidentielle 2027",font=ImageFont.truetype(F,58),fill=(29,29,31))
d.text((80,284),"Sondages, programmes comparés et test : qui vous ressemble ?",font=ImageFont.truetype(F2,32),fill=(110,110,115))
ids=[c["id"] for c in json.load(open(os.path.join(ROOT,"src","data","c.json"),encoding="utf-8"))]
for k,cid in enumerate(ids):
    ph=Image.open(f"{OUT}/img/{cid}.webp").convert("RGB");side=min(ph.size);ph=ph.crop((0,0,side,side)).resize((118,118))
    m=Image.new("L",(118,118),0);ImageDraw.Draw(m).ellipse((0,0,117,117),fill=255)
    og.paste(ph,(80+k*132,420),m)
og.save(f"{OUT}/og.png",optimize=False)
s=s.replace(f'{BASE}/og.png',f'{BASE}/og.png')
s=re.sub(r'<link rel="icon" href="data:[^"]*">','<link rel="icon" href="/favicon.png" type="image/png"><link rel="apple-touch-icon" href="/apple-touch-icon.png">',s,count=1)
open(f"{OUT}/.nojekyll","w").close()
if "github.io" not in BASE:   # nom de domaine personnel : GitHub Pages le lit dans ce fichier
    open(f"{OUT}/CNAME","w").write(BASE.split("//",1)[1].strip("/")+"\n")
# CSS et JS partagés (mis en cache d'une page à l'autre)
# CSS : gardé en ligne (27 Ko, évite une requête bloquante, meilleur LCP) ; copie de référence dans style.css
m=re.search(r"<style>(.*?)</style>",s,re.S);open(f"{OUT}/style.css","w",encoding="utf-8").write(m.group(1))
CSP="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://polypolitique.goatcounter.com; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; upgrade-insecure-requests"
s=s.replace('<meta charset="utf-8">','<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="'+CSP+'">',1)
m0=s.find('<script id="thm">');m1=s.find("</script>",m0)
assert m0>0,"script thm introuvable"
open(f"{OUT}/theme.js","w",encoding="utf-8").write(s[m0+17:m1]);s=s[:m0]+'<script src="/theme.js"></script>'+s[m1+9:]
k=s.rfind("<script>");e2=s.find("</script>",k);open(f"{OUT}/app.js","w",encoding="utf-8").write(s[k+8:e2]);s=s[:k]+'<script src="/app.js" defer></script>'+s[e2+9:]
# 4. routes
routes=["/","/actualites/","/sondages/","/test/","/programmes/"]+[f"/programmes/{t[0]}/" for t in THM]+["/jeux/","/presidentielle-2027/","/a-propos/"]+[f"/candidat/{c}/" for c in ids]
for r in routes:
    os.makedirs(OUT+r,exist_ok=True);open(OUT+r+"index.html","w",encoding="utf-8").write(s)
# 5. pré-rendu avec Chrome
srv=subprocess.Popen([sys.executable,"-m","http.server","8765","--bind","127.0.0.1"],cwd=OUT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);time.sleep(1)
FAQ=re.findall(r'<details[^>]*><summary><h3>(.*?)</h3></summary>(.*?)</details>',s[s.find('id="guide"'):s.find('id="methode"')],re.S)
def txt(x): return re.sub(r"\s+"," ",H.unescape(re.sub(r"<[^>]+>","",x))).strip()
try:
  for r in routes:
    dom=subprocess.run(["google-chrome","--headless=new","--no-sandbox","--disable-gpu","--no-proxy-server","--window-size=1200,900","--virtual-time-budget=6000","--dump-dom",f"http://127.0.0.1:8765{r}"],capture_output=True,text=True,timeout=90).stdout
    assert "<html" in dom,r
    dom=re.sub(r'\ssrc="data:image/png;base64,[^"]*"','',dom)
    # ne garder que les sections de la page (pas de contenu caché dupliqué)
    dom=re.sub(r'<section[^>]*\shidden=""[^>]*>.*?</section>\s*','',dom,flags=re.S) if True else dom
    if r.startswith("/candidat/"): dom=re.sub(r'<main id="home"[^>]*>.*?</main>','<main id="home" tabindex="-1" hidden=""></main>',dom,count=1,flags=re.S)
    if r.startswith("/candidat/"): dom=dom.replace('<img src="/img/','<img fetchpriority="high" src="/img/',1)
    ld=[]
    if r!="/":
        title=re.search(r'<h1 id="pht"[^>]*>(.*?)</h1>',dom) ; t=txt(re.search(r"<title>(.*?)</title>",dom).group(1)).split(" · ")[0]
        crumbs=[{"@type":"ListItem","position":1,"name":"Accueil","item":BASE+"/"}]
        if r.startswith("/programmes/") and r!="/programmes/": crumbs.append({"@type":"ListItem","position":2,"name":"Programmes","item":BASE+"/programmes/"})
        crumbs.append({"@type":"ListItem","position":len(crumbs)+1,"name":t,"item":BASE+r})
        ld.append({"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":crumbs})
    if r=="/presidentielle-2027/":
        faqs=[]
        for q,a in FAQ:
            if 'id="faq' in a:
                fm=re.search(r'<div id="%s">(.*?)</div>'%re.search(r'id="(faq\w)"',a).group(1),dom,re.S)
                if not fm or not fm.group(1).strip(): raise SystemExit("FAQ non rendue : "+r)
                a=fm.group(1)
            faqs.append({"@type":"Question","name":txt(q),"acceptedAnswer":{"@type":"Answer","text":txt(a)}})
        ld.append({"@context":"https://schema.org","@type":"FAQPage","mainEntity":faqs})
    extra="".join(f'<script type="application/ld+json">{json.dumps(x,ensure_ascii=False)}</script>' for x in ld)
    dom=dom.replace("</head>",extra+"</head>",1)
    open(OUT+r+"index.html","w",encoding="utf-8").write("<!DOCTYPE html>\n"+dom)
    print("ok",r,len(dom)//1024,"Ko")
finally: srv.terminate()
# 6. 404, sitemap, robots
open(f"{OUT}/404.html","w",encoding="utf-8").write(f'''<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Page introuvable · Polypolitique</title><link rel="icon" href="/favicon.png"><style>body{{font:17px -apple-system,BlinkMacSystemFont,Inter,system-ui,sans-serif;background:#f5f5f7;color:#1d1d1f;display:grid;place-items:center;min-height:90vh;text-align:center;margin:0;padding:20px}}a{{color:#0071e3}}h1{{font-size:40px;margin:0 0 8px}}</style></head><body><main><img src="/logo.png" width="64" height="64" alt=""><h1>Page introuvable</h1><p>Cette page n'existe pas ou a changé d'adresse.</p><p><a href="/">Retour à l'accueil</a> · <a href="/sondages/">Sondages</a> · <a href="/test/">Faire le test</a></p></main></body></html>''')
prio={"/":"1.0","/actualites/":"0.9","/sondages/":"0.9","/test/":"0.9","/programmes/":"0.9","/presidentielle-2027/":"0.8"}
open(f"{OUT}/sitemap.xml","w").write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+"".join(f"  <url><loc>{BASE}{r}</loc><lastmod>{TODAY}</lastmod><changefreq>daily</changefreq><priority>{prio.get(r,'0.7')}</priority></url>\n" for r in routes)+"</urlset>\n")
open(f"{OUT}/robots.txt","w").write(f"User-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n")
print("Pages :",len(routes))
