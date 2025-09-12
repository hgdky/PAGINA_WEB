# scraper.py
import os
import json
import hashlib
from pathlib import Path
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from datetime import datetime

BASE_URL = "https://rpp.pe/lima/actualidad/temblor-en-lima-asi-se-sintio-el-fuerte-sismo-de-magnitud-61-en-diferentes-partes-de-la-capital-noticia-1641003?ref=rpp"

OUT = Path(".")
ART_DIR = OUT / "articles"
THUMBS_DIR = OUT / "thumbs"
DATA_DIR = OUT / "data"
DATA_FILE = DATA_DIR / "noticias.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
}

def ensure_dirs():
    for d in (ART_DIR, THUMBS_DIR, DATA_DIR):
        d.mkdir(parents=True, exist_ok=True)

def norm_hash(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()

def load_data():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return []

def save_data(data):
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def download_binary(url, folder, session, default_ext=""):
    if not url:
        return ""
    try:
        r = session.get(url, headers=HEADERS, timeout=20)
        r.raise_for_status()
        ext = Path(url.split("?")[0]).suffix or default_ext or ".bin"
        name = norm_hash(url) + ext
        path = folder / name
        path.write_bytes(r.content)
        return str(path.relative_to(OUT))
    except Exception:
        return ""

def iso_date_from_time_tag(time_tag):
    if not time_tag:
        return None
    if time_tag.has_attr("datetime"):
        return time_tag["datetime"]
    txt = time_tag.get_text(strip=True)
    # fallback simple parse attempts (year-first)
    try:
        return datetime.fromisoformat(txt).isoformat()
    except Exception:
        try:
            return datetime.strptime(txt, "%d/%m/%Y").isoformat()
        except Exception:
            return None

def make_article_html(titulo, fecha, categoria, contenido_html, imagen_rel):
    css = """
    <style>
    body{font-family:Arial,Helvetica,sans-serif;margin:20px;max-width:900px}
    .meta{color:#555;font-size:14px;margin-bottom:8px}
    .hero img{max-width:100%;height:auto;display:block;margin:12px 0}
    </style>
    """
    img_tag = f"<div class='hero'><img src='{imagen_rel}' alt=''></div>" if imagen_rel else ""
    html = f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><title>{titulo}</title>{css}</head>
<body>
<h1>{titulo}</h1>
<div class="meta">Fecha: {fecha} — Categoría: {categoria}</div>
{img_tag}
<hr>
{contenido_html}
</body>
</html>"""
    return html

def generate_index_html(items):
    # items: list of dicts sorted desc by fecha
    thumbs_html = ""
    for it in items:
        thumb = it.get("thumb") or it.get("imagen") or ""
        thumb_src = thumb if thumb.startswith("http") else ("./" + thumb if thumb else "")
        # link to article file
        file_link = "./" + it["file"]
        titulo = it["titulo"]
        fecha = it["fecha"]
        thumbs_html += f"""
        <div class="thumb">
          <a href="{file_link}">
            <img src="{thumb_src}" alt="" />
            <div class="t">{titulo}</div>
            <div class="d">{fecha}</div>
          </a>
        </div>
        """

    # main is the first item
    main_item = items[0] if items else None
    main_html = ""
    if main_item:
        # include article content inline by reading file
        main_file = OUT / main_item["file"]
        if main_file.exists():
            main_html = main_file.read_text(encoding="utf-8")
        else:
            # fallback minimal
            main_html = f"<h1>{main_item['titulo']}</h1><div>{main_item['fecha']}</div>"
    else:
        main_html = "<h1>No hay noticias</h1>"

    page = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Noticias - Portada</title>
<style>
body{{font-family:Arial,Helvetica,sans-serif;margin:0;padding:0}}
.wrapper{{display:flex;gap:12px}}
.sidebar{{width:260px;padding:12px;background:#f5f5f5;height:100vh;overflow:auto;box-sizing:border-box}}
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

def main():
    ensure_dirs()
    session = requests.Session()
    resp = session.get(BASE_URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # extract fields
    titulo_tag = soup.find("h1")
    titulo = titulo_tag.get_text(strip=True) if titulo_tag else "Sin título"

    time_tag = soup.find("time")
    fecha = iso_date_from_time_tag(time_tag) or datetime.utcnow().isoformat()

    cat_meta = soup.select_one('meta[property="article:section"]')
    if cat_meta and cat_meta.has_attr("content"):
        categoria = cat_meta["content"]
    else:
        crumb = soup.select_one('.breadcrumb a')
        categoria = crumb.get_text(strip=True) if crumb else "Sin categoría"

    # article body
    article = soup.select_one("div.article-body") or soup.select_one("article") or soup
    parrafos = article.find_all("p")
    contenido_html = "".join(str(p) for p in parrafos)

    # imagen principal (og:image)
    img_meta = soup.select_one('meta[property="og:image"]')
    imagen_url = img_meta["content"] if img_meta and img_meta.has_attr("content") else None
    thumb_rel = ""
    if imagen_url:
        thumb_rel = download_binary(imagen_url, THUMBS_DIR, session, default_ext=".jpg")
        # make relative path used in html
        if thumb_rel:
            thumb_rel = "./" + thumb_rel

    # create a stable id for the article by URL hash
    art_id = norm_hash(BASE_URL)
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    filename = f"articles/noticia_{timestamp}_{art_id}.html"

    # write article file (use local thumb path in article)
    img_rel_for_article = thumb_rel or imagen_url or ""
    article_html = make_article_html(titulo, fecha, categoria, contenido_html, img_rel_for_article)
    (OUT / filename).write_text(article_html, encoding="utf-8")

    # load history and insert if new (compare by hash)
    data = load_data()
    # check duplicate by id or title+date
    exists = any(d.get("id")==art_id or (d.get("titulo")==titulo and d.get("fecha")==fecha) for d in data)
    if not exists:
        entry = {
            "id": art_id,
            "titulo": titulo,
            "fecha": fecha,
            "categoria": categoria,
            "file": filename,
            "imagen": imagen_url or "",
            "thumb": thumb_rel or ""
        }
        data.insert(0, entry)  # newest first
        # optional: keep only N items, e.g., 50
        data = data[:50]
        save_data(data)

    # regenerate index with newest first
    # ensure sorting by fecha (ISO) desc
    def sort_key(x):
        try:
            return x.get("fecha","")
        except:
            return ""
    data_sorted = sorted(data, key=sort_key, reverse=True)
    generate_index_html(data_sorted)

    print("Hecho. index.html e historial actualizados.")

if __name__ == "__main__":
    main()
