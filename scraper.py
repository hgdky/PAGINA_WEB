# scraper.py
import re
import os
import hashlib
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://rpp.pe/lima/actualidad/temblor-en-lima-asi-se-sintio-el-fuerte-sismo-de-magnitud-61-en-diferentes-partes-de-la-capital-noticia-1641003?ref=rpp"
OUT_DIR = Path(".")  # raíz del repo (GitHub Pages publicará esto)
ASSETS_DIR = OUT_DIR / "assets"
CSS_DIR = ASSETS_DIR / "css"
IMG_DIR = ASSETS_DIR / "images"
OTHER_DIR = ASSETS_DIR / "other"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
}

# util
def ensure_dirs():
    for d in (ASSETS_DIR, CSS_DIR, IMG_DIR, OTHER_DIR):
        d.mkdir(parents=True, exist_ok=True)

def hashed_name(url, ext=""):
    h = hashlib.md5(url.encode("utf-8")).hexdigest()
    if not ext:
        p = urlparse(url).path
        _, e = os.path.splitext(p)
        ext = e or ""
    return f"{h}{ext}"

def download_binary(url, folder, session, default_ext=""):
    if not url:
        return ""
    url = url.split("?")[0]
    local_name = hashed_name(url, ext=os.path.splitext(urlparse(url).path)[1] or default_ext)
    local_path = folder / local_name
    if local_path.exists():
        return str(local_path.relative_to(OUT_DIR))
    try:
        r = session.get(url, headers=HEADERS, timeout=20)
        r.raise_for_status()
        with open(local_path, "wb") as f:
            f.write(r.content)
        return str(local_path.relative_to(OUT_DIR))
    except Exception:
        return ""

def download_text(url, folder, session):
    if not url:
        return ""
    try:
        r = session.get(url, headers=HEADERS, timeout=20)
        r.raise_for_status()
        # derive filename from hash
        fname = hashed_name(url, ext=".css")
        path = folder / fname
        path.write_text(r.text, encoding="utf-8")
        return path
    except Exception:
        return None

def abs_url(base, link):
    return urljoin(base, link)

def rewrite_css_and_fetch_resources(css_text, css_base_url, session):
    # Encuentra todas las urls(...) y las descarga
    def repl(match):
        raw = match.group(1).strip().strip('\'"')
        if raw.lower().startswith("data:"):
            return f"url('{raw}')"  # deja inline
        resource_url = abs_url(css_base_url, raw)
        local = download_binary(resource_url, OTHER_DIR, session)
        if local:
            return f"url('/{local}')"
        else:
            return f"url('{resource_url}')"
    new_css = re.sub(r"url\(([^)]+)\)", repl, css_text, flags=re.IGNORECASE)
    return new_css

def main():
    ensure_dirs()
    session = requests.Session()
    res = session.get(BASE_URL, headers=HEADERS, timeout=20)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    # Título
    titulo_tag = soup.find("h1")
    titulo = titulo_tag.get_text(strip=True) if titulo_tag else "No encontrado"

    # Fecha
    time_tag = soup.find("time")
    fecha = time_tag["datetime"] if time_tag and time_tag.has_attr("datetime") else "No encontrado"

    # Categoría
    cat = soup.select_one('meta[property="article:section"]')
    if cat and cat.has_attr("content"):
        categoria = cat["content"]
    else:
        crumb = soup.select_one('.breadcrumb a')
        categoria = crumb.get_text(strip=True) if crumb else "No encontrado"

    # Contenido y imágenes inline del artículo
    article = soup.select_one("div.article-body") or soup.select_one("article") or soup
    # descargar todas las img dentro del artículo y reescribir src
    for img in article.select("img"):
        src = img.get("src") or img.get("data-src") or ""
        if not src:
            continue
        full = abs_url(BASE_URL, src)
        local = download_binary(full, IMG_DIR, session)
        if local:
            img["src"] = f"/{local}"
            # eliminar atributos que puedan pedir lazy-loading a JS
            for a in ["data-src", "srcset", "data-srcset"]:
                if a in img.attrs:
                    del img.attrs[a]
        else:
            img["src"] = full

    # Texto: conservar los <p> del artículo (ya con imgs actualizados)
    parrafos_html = "".join(str(p) for p in article.select("p") or [])

    # Imagen principal via og:image
    img_meta = soup.select_one('meta[property="og:image"]')
    portada_local_tag = ""
    if img_meta and img_meta.has_attr("content"):
        portada_url = abs_url(BASE_URL, img_meta["content"])
        local_portada = download_binary(portada_url, IMG_DIR, session)
        if local_portada:
            portada_local_tag = f"<div class='img-container'><img src='/{local_portada}' alt='Imagen principal'></div>"
        else:
            portada_local_tag = f"<div class='img-container'><img src='{portada_url}' alt='Imagen principal'></div>"

    # Descargar y procesar CSS links
    new_css_links = []
    for link in soup.find_all("link", rel=lambda x: x and "stylesheet" in x):
        href = link.get("href")
        if not href:
            continue
        css_url = abs_url(BASE_URL, href)
        css_path = download_text(css_url, CSS_DIR, session)
        if css_path:
            # leer CSS y reescribir recursos dentro (fonts, images)
            css_text = css_path.read_text(encoding="utf-8")
            css_base = css_url
            new_css_text = rewrite_css_and_fetch_resources(css_text, css_base, session)
            css_path.write_text(new_css_text, encoding="utf-8")
            new_css_links.append(f"/{css_path.relative_to(OUT_DIR)}")
        else:
            new_css_links.append(css_url)

    # Construir head con CSS locales (preferibles)
    css_head = "\n".join([f'<link rel="stylesheet" href="{u}">' for u in new_css_links])

    # HTML final
    html = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{titulo}</title>
{css_head}
<style>
body {{ font-family: Arial, sans-serif; margin: 24px; max-width:900px; }}
h1 {{ color: #d32f2f; }}
.time, .cat {{ color: #555; font-size: 14px; }}
.img-container img {{ max-width: 100%; height: auto; display:block; margin: 16px 0; }}
</style>
</head>
<body>
<h1>{titulo}</h1>
<div class="time">Fecha: {fecha}</div>
<div class="cat">Categoría: {categoria}</div>
{portada_local_tag}
<hr>
{parrafos_html}

<iframe 
  src="https://rpp.pe/lima/actualidad/temblor-en-lima-asi-se-sintio-el-fuerte-sismo-de-magnitud-61-en-diferentes-partes-de-la-capital-noticia-1641003"
  width="560"
  height="315"
  frameborder="0"
  allowfullscreen>
</iframe>

</body>
</html>"""

    (OUT_DIR / "index.html").write_text(html, encoding="utf-8")
    print("index.html creado y assets descargados en /assets (css, images, other)")

if __name__ == "__main__":
    main()
