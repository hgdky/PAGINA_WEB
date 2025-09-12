# scraper.py
import os
import json
import time
import hashlib
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
from datetime import datetime

# --- CONFIG ---
LIST_URL = "https://rpp.pe/lima/actualidad"
BASE_DOMAIN = "https://rpp.pe"
OUT = Path(".")
ART_DIR = OUT / "articles"
THUMB_DIR = OUT / "thumbs"
DATA_DIR = OUT / "data"
DATA_FILE = DATA_DIR / "noticias.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
}
# delay between requests to be polite (segundos)
REQUEST_DELAY = 1.0

# --- HELPERS ---
def ensure_dirs():
    for d in (ART_DIR, THUMB_DIR, DATA_DIR):
        d.mkdir(parents=True, exist_ok=True)

def h(s: str):
    return hashlib.md5(s.encode("utf-8")).hexdigest()

def rel_path(p: Path):
    return "./" + str(p.relative_to(OUT)).replace("\\", "/")

def load_history():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return []

def save_history(data):
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def download_binary(session, url, folder: Path, default_ext=".bin"):
    if not url:
        return ""
    try:
        # normalize url (drop query for filename)
        parsed = urlparse(url)
        ext = Path(parsed.path).suffix or default_ext
        fname = h(url) + ext
        out = folder / fname
        if out.exists():
            return out
        r = session.get(url, headers=HEADERS, timeout=20)
        r.raise_for_status()
        out.write_bytes(r.content)
        return out
    except Exception:
        return None

def safe_get_text(node):
    return node.get_text(strip=True) if node else ""

def parse_time_iso(time_tag):
    if not time_tag:
        return None
    if time_tag.has_attr("datetime"):
        return time_tag["datetime"]
    txt = time_tag.get_text(strip=True)
    # try some common formats fallback
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d/%m/%Y", "%d %B %Y"):
        try:
            return datetime.strptime(txt, fmt).isoformat()
        except Exception:
            pass
    return None

# --- SCRAPING FUNCTIONS ---
def get_article_links(session):
    """Extrae links únicos de la página de lista que contengan 'noticia-'"""
    r = session.get(LIST_URL, headers=HEADERS, timeout=20)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    anchors = soup.find_all("a", href=True)
    urls = []
    for a in anchors:
        href = a["href"]
        if "noticia-" in href:
            full = urljoin(BASE_DOMAIN, href)
            # limpiar fragment y queries para comparar
            u_clean = full.split("?")[0].split("#")[0]
            if u_clean not in urls:
                urls.append(u_clean)
    return urls

def scrape_article(session, url):
    """Devuelve diccionario con fields o None si falla"""
    try:
        r = session.get(url, headers=HEADERS, timeout=20)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")

        # título
        titulo = safe_get_text(soup.find("h1")) or "Sin título"

        # fecha
        time_tag = soup.find("time")
        fecha = parse_time_iso(time_tag) or datetime.utcnow().isoformat()

        # categoría (meta o breadcrumb)
        cat_meta = soup.select_one('meta[property="article:section"]')
        if cat_meta and cat_meta.has_attr("content"):
            categoria = cat_meta["content"]
        else:
            crumb = soup.select_one('.breadcrumb a')
            categoria = safe_get_text(crumb) or "Sin categoría"

        # body: div.article-body o article o todo el doc
        article_node = soup.select_one("div.article-body") or soup.select_one("article") or soup
        # Descargar y reescribir imágenes dentro del article_node
        for img in article_node.select("img"):
            src = img.get("src") or img.get("data-src") or ""
            if not src:
                continue
            full_src = urljoin(url, src)
            local = download_binary(session, full_src, THUMB_DIR, default_ext=".jpg")
            if local:
                img["src"] = rel_path(local)
                # limpiar atributos que rompen
                for a in ["data-src", "srcset", "data-srcset"]:
                    if a in img.attrs:
                        del img.attrs[a]
            else:
                img["src"] = full_src  # fallback

        # construir contenido HTML con los párrafos (mantener imágenes ya rescritas)
        parrafos = article_node.find_all(["p", "h2", "h3", "figure", "blockquote"])
        contenido_html = "".join(str(p) for p in parrafos) if parrafos else str(article_node)

        # imagen principal (og:image)
        img_meta = soup.select_one('meta[property="og:image"]')
        og_image = img_meta["content"] if img_meta and img_meta.has_attr("content") else None
        thumb_rel = ""
        if og_image:
            local_thumb = download_binary(session, og_image, THUMB_DIR, default_ext=".jpg")
            if local_thumb:
                thumb_rel = rel_path(local_thumb)
            else:
                thumb_rel = og_image

        # build result
        return {
            "url": url,
            "titulo": titulo,
            "fecha": fecha,
            "categoria": categoria,
            "contenido_html": contenido_html,
            "og_image": og_image,
            "thumb": thumb_rel
        }
    except Exception as e:
        # no interrumpe todo el proceso si falla una nota
        print(f"ERROR scraping {url}: {e}")
        return None

def write_article_file(item):
    """Crea un archivo HTML en articles/ y devuelve la ruta relativa"""
    ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    uid = h(item["url"])
    fname = f"noticia_{ts}_{uid}.html"
    out_path = ART_DIR / fname
    # construir HTML simple
    img_tag = f"<div class='hero'><img src='{item['thumb']}' alt=''></div>" if item.get("thumb") else ""
    html = f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><title>{item['titulo']}</title>
<style>
body{{font-family:Arial,Helvetica,sans-serif;margin:20px;max-width:900px}}
.meta{{color:#555;font-size:14px;margin-bottom:8px}}
.hero img{{max-width:100%;height:auto;display:block;margin:12px 0}}
</style>
</head>
<body>
<h1>{item['titulo']}</h1>
<div class="meta">Fecha: {item['fecha']} — Categoría: {item['categoria']}</div>
{img_tag}
<hr>
{item['contenido_html']}
<div style="margin-top:20px;font-size:12px;color:#666">Fuente: <a href="{item['url']}" target="_blank">RPP</a></div>
</body>
</html>"""
    out_path.write_text(html, encoding="utf-8")
    return rel_path(out_path)

def generate_index(history):
    """Crea index.html: columna izquierda con miniaturas y contenido principal = noticia más reciente"""
    # asegurarse sorted desc por fecha (si las fechas no son ISO, pueden quedar mal; pero usualmente lo son)
    def keyf(x):
        return x.get("fecha", "")
    items = sorted(history, key=keyf, reverse=True)
    # thumbnails html
    thumbs_html = ""
    for it in items:
        thumb = it.get("thumb", "")
        thumb_src = thumb if thumb.startswith("http") or thumb.startswith("./") else "./" + thumb
        thumbs_html += f"""
        <div class="thumb">
          <a href="{it['file']}">
            <img src="{thumb_src}" alt="">
            <div class="t">{it['titulo']}</div>
            <div class="d">{it['fecha']}</div>
          </a>
        </div>"""
    # main: inline article file of first item if exists
    main_html = "<h1>No hay noticias</h1>"
    if items:
        main_path = Path(items[0]["file"].lstrip("./"))
        if main_path.exists():
            main_html = main_path.read_text(encoding="utf-8")
        else:
            # fallback minimal
            main_html = f"<h1>{items[0]['titulo']}</h1><div>{items[0]['fecha']}</div>"

    page = f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Portada - Noticias</title>
<style>
body{{font-family:Arial,Helvetica,sans-serif;margin:0;padding:0}}
.wrapper{{display:flex;gap:12px}}
.sidebar{{width:300px;padding:12px;background:#f5f5f5;height:100vh;overflow:auto;box-sizing:border-box}}
.content{{flex:1;padding:20px;box-sizing:border-box}}
.thumb{{margin-bottom:12px}}
.thumb img{{width:100%;height:120px;object-fit:cover}}
.thumb .t{{font-size:14px;font-weight:600;margin-top:6px}}
.thumb .d{{font-size:12px;color:#666}}
a{{color:inherit;text-decoration:none}}
@media(max-width:800px){{
  .wrapper{{flex-direction:column}}
  .sidebar{{width:100%;height:auto}}
}}
</style>
</head>
<body>
<div class="wrapper">
  <div class="sidebar">
    <h2>Otras noticias</h2>
    {thumbs_html}
  </div>
  <div class="content">
    {main_html}
  </div>
</div>
</body>
</html>"""
    (OUT / "index.html").write_text(page, encoding="utf-8")

# --- MAIN ---
def main():
    ensure_dirs()
    session = requests.Session()

    # 1) leer historial local
    history = load_history()

    # 2) obtener links desde la página de listado
    print("Extrayendo links de listado...")
    links = get_article_links(session)
    print(f"Encontrados {len(links)} links (filtrados por 'noticia-').")

    # 3) procesar cada link (de más antiguo a más nuevo sería mejor, pero aquí procesamos en el orden encontrado)
    added = 0
    for url in links:
        # si ya existe por url en history, saltar
        if any(h.get("url","")==url for h in history):
            print("Ya existe:", url)
            continue
        item = scrape_article(session, url)
        if not item:
            continue
        # crear archivo article
        file_rel = write_article_file(item)
        # guardar entrada en history
        entry = {
            "id": h(url),
            "url": url,
            "titulo": item["titulo"],
            "fecha": item["fecha"],
            "categoria": item["categoria"],
            "file": file_rel,
            "thumb": item["thumb"] or ""
        }
        history.insert(0, entry)  # newest first
        added += 1
        # ser amable con el servidor
        time.sleep(REQUEST_DELAY)

    if added:
        print(f"Se agregaron {added} noticias.")
    else:
        print("No hay noticias nuevas.")

    # limitar historial (opcional) a N items
    history = history[:200]

    # 4) guardar historial y regenerar index
    save_history(history)
    generate_index(history)
    print("index.html y data/noticias.json actualizados.")

if __name__ == "__main__":
    main()
