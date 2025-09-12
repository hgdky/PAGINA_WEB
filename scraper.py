# scraper.py (Reemplaza tu scraper actual con este)
import os, json, time, hashlib
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
from datetime import datetime

LIST_URL = "https://rpp.pe/lima/actualidad"
BASE_DOMAIN = "https://rpp.pe"
OUT = Path(".")
ART_DIR = OUT / "articles"
THUMB_DIR = OUT / "thumbs"
DATA_DIR = OUT / "data"
DATA_FILE = DATA_DIR / "noticias.json"
HEADERS = {"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
REQUEST_DELAY = 1.0

def ensure_dirs():
    for d in (ART_DIR, THUMB_DIR, DATA_DIR):
        d.mkdir(parents=True, exist_ok=True)

def h(s): return hashlib.md5(s.encode("utf-8")).hexdigest()
def rel(p): return "./" + str(p.relative_to(OUT)).replace("\\","/")

def load_history():
    if DATA_FILE.exists(): return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return []
def save_history(d): DATA_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

def download_binary(session, url, folder: Path, default_ext=".bin"):
    if not url: return None
    try:
        parsed = urlparse(url.split("?")[0])
        ext = Path(parsed.path).suffix or default_ext
        fname = h(url) + ext
        out = folder / fname
        if out.exists(): return out
        r = session.get(url, headers=HEADERS, timeout=20)
        r.raise_for_status()
        out.write_bytes(r.content)
        return out
    except Exception:
        return None

def safe_text(n): return n.get_text(strip=True) if n else ""

def get_list_links(session):
    r = session.get(LIST_URL, headers=HEADERS, timeout=20); r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    anchors = soup.find_all("a", href=True)
    urls = []
    for a in anchors:
        href = a["href"]
        if "noticia-" in href:
            full = urljoin(BASE_DOMAIN, href)
            u = full.split("?")[0].split("#")[0]
            if u not in urls: urls.append(u)
    return urls

def parse_time_iso(n):
    if not n: return datetime.utcnow().isoformat()
    if n.has_attr("datetime"): return n["datetime"]
    txt = safe_text(n)
    try:
        return datetime.fromisoformat(txt).isoformat()
    except:
        return txt

def scrape_article(session, url):
    try:
        r = session.get(url, headers=HEADERS, timeout=20); r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        titulo = safe_text(soup.find("h1")) or "Sin título"
        time_tag = soup.find("time"); fecha = parse_time_iso(time_tag)
        cat_meta = soup.select_one('meta[property="article:section"]')
        categoria = (cat_meta["content"] if cat_meta and cat_meta.has_attr("content") else (safe_text(soup.select_one('.breadcrumb a')) or "Sin categoría"))
        article_node = soup.select_one("div.article-body") or soup.select_one("article") or soup

        # descargar y reescribir imágenes dentro del article
        for img in article_node.select("img"):
            src = img.get("src") or img.get("data-src") or ""
            if not src: continue
            full = urljoin(url, src)
            local = download_binary(session, full, THUMB_DIR, default_ext=".jpg")
            if local:
                img["src"] = rel(local)
                for a in ["data-src","srcset","data-srcset"]: 
                    if a in img.attrs: del img.attrs[a]
            else:
                img["src"] = full

        # detectar iframes/videos y conservar el iframe src (no descargar)
        for iframe in article_node.select("iframe"):
            src = iframe.get("src") or ""
            if src:
                iframe["src"] = urljoin(url, src)

        # construir contenido (con imágenes reescritas y iframes)
        contenido_html = "".join(str(tag) for tag in article_node.find_all(["p","h2","h3","figure","blockquote","iframe","video"]))

        # og:image como thumbnail
        img_meta = soup.select_one('meta[property="og:image"]')
        og = img_meta["content"] if img_meta and img_meta.has_attr("content") else None
        thumb_rel = ""
        if og:
            local = download_binary(session, og, THUMB_DIR, default_ext=".jpg")
            thumb_rel = rel(local) if local else og

        return {"url":url,"titulo":titulo,"fecha":fecha,"categoria":categoria,"contenido_html":contenido_html,"og_image":og,"thumb":thumb_rel}
    except Exception as e:
        print("ERROR scraping", url, e); return None

def write_article(item):
    ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    uid = h(item["url"])
    fname = f"noticia_{ts}_{uid}.html"
    path = ART_DIR / fname
    img_tag = f"<div class='hero'><img src='{item['thumb']}' alt=''></div>" if item.get("thumb") else ""
    html = f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{item['titulo']}</title>
    <meta name="viewport" content="width=device-width,initial-scale=1"><style>
    body{{font-family:Arial,Helvetica,sans-serif;margin:20px;max-width:900px}}
    .meta{{color:#555;font-size:14px;margin-bottom:8px}}
    .hero img{{max-width:100%;height:auto;display:block;margin:12px 0}}
    iframe,video{{max-width:100%;height:auto}}
    </style></head><body>
    <h1>{item['titulo']}</h1><div class='meta'>Fecha: {item['fecha']} — Categoría: {item['categoria']}</div>
    {img_tag}<hr>{item['contenido_html']}
    <div style="margin-top:18px;font-size:12px;color:#666">Fuente: <a href="{item['url']}" target="_blank">RPP</a></div>
    </body></html>"""
    path.write_text(html, encoding="utf-8")
    return rel(path)

def generate_index(history):
    items = sorted(history, key=lambda x: x.get("fecha",""), reverse=True)
    thumbs_html = ""
    for it in items:
        thumb = it.get("thumb","")
        thumb_src = thumb if thumb.startswith("http") or thumb.startswith("./") else "./"+thumb
        thumbs_html += f"""<div class="slide-item"><a href="{it['file']}"><img src="{thumb_src}" alt=""><div class="t">{it['titulo']}</div><div class="d">{it['fecha']}</div></a></div>"""

    main_html = "<h1>No hay noticias</h1>"
    if items:
        p = Path(items[0]["file"].lstrip("./"))
        if p.exists(): main_html = p.read_text(encoding="utf-8")
        else: main_html = f"<h1>{items[0]['titulo']}</h1><div>{items[0]['fecha']}</div>"

    page = f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Portada</title>
    <style>
    body{{font-family:Arial,Helvetica,sans-serif;margin:0;padding:0}}
    .wrap{{display:flex;gap:12px}}
    .sidebar{{width:320px;padding:12px;background:#f5f5f5;height:100vh;box-sizing:border-box;position:relative;overflow:hidden}}
    .slider{{height:calc(100vh - 100px);overflow:hidden;position:relative}}
    .slide-list{{display:flex;flex-direction:column;transition:transform .35s ease}}
    .slide-item{{padding:6px 0;border-bottom:1px solid #eee}}
    .slide-item img{{width:100%;height:100px;object-fit:cover;display:block}}
    .content{{flex:1;padding:20px;box-sizing:border-box;overflow:auto;min-height:100vh}}
    .controls{position:absolute;right:8px;top:8px;display:flex;flex-direction:column;gap:6px}
    .btn{background:#fff;border:1px solid #ddd;padding:6px;border-radius:4px;cursor:pointer}
    @media(max-width:900px){{.wrap{{flex-direction:column}} .sidebar{{width:100%;height:auto}}}}
    </style>
    </head><body>
    <div class="wrap">
      <div class="sidebar">
        <h3>Noticias</h3>
        <div class="controls"><button class="btn" id="up">▲</button><button class="btn" id="down">▼</button></div>
        <div class="slider"><div class="slide-list" id="slides">{thumbs_html}</div></div>
      </div>
      <div class="content" id="main">{main_html}</div>
    </div>
    <script>
    (function(){
      const list = document.getElementById('slides');
      const up = document.getElementById('up'), down = document.getElementById('down');
      const itemH = (()=>{const it=list.querySelector('.slide-item'); return it?it.offsetHeight:120})();
      let index=0;
      function clamp(v){ const max = Math.max(0, list.children.length - Math.floor((window.innerHeight-140)/itemH)); return Math.min(Math.max(0,v), max); }
      function update(){ list.style.transform = 'translateY(' + (-index*itemH) + 'px)'; }
      up.onclick = ()=>{ index = clamp(index-1); update(); }
      down.onclick = ()=>{ index = clamp(index+1); update(); }
      // click de miniatura: cargar artículo en content sin navegar
      list.addEventListener('click', async (e)=>{
        const a = e.target.closest('a'); if(!a) return;
        e.preventDefault();
        const href = a.getAttribute('href');
        // fetch article html and place in #main
        try{ const res = await fetch(href); if(res.ok){ const txt = await res.text(); document.getElementById('main').innerHTML = txt; window.scrollTo(0,0); } else { window.location.href = href; } } catch(err){ window.location.href = href; }
      });
    })();
    </script>
    </body></html>"""
    (OUT/"index.html").write_text(page, encoding="utf-8")

def main():
    ensure_dirs()
    s = requests.Session()
    history = load_history()
    links = get_list_links(s)
    added = 0
    for u in links:
        if any(h.get("url","")==u for h in history): print("exists", u); continue
        it = scrape_article(s, u)
        if not it: continue
        file_rel = write_article(it)
        entry = {"id": h(u), "url":u, "titulo":it["titulo"], "fecha":it["fecha"], "categoria":it["categoria"], "file": file_rel, "thumb": it.get("thumb","")}
        history.insert(0, entry)
        added += 1
        time.sleep(REQUEST_DELAY)
    history = history[:400]
    save_history(history)
    generate_index(history)
    print("Hecho. index.html, articles/, thumbs/ y data/ actualizados.")

if __name__ == "__main__": main()
