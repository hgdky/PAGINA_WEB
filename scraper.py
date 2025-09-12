import requests
from bs4 import BeautifulSoup

url = "https://rpp.pe/lima/actualidad/temblor-en-lima-asi-se-sintio-el-fuerte-sismo-de-magnitud-61-en-diferentes-partes-de-la-capital-noticia-1641003?ref=rpp"
res = requests.get(url)
soup = BeautifulSoup(res.text, "html.parser")

# ---------- Título ----------
titulo_tag = soup.find("h1")
titulo = titulo_tag.get_text(strip=True) if titulo_tag else "No encontrado"

# ---------- Fecha ----------
time_tag = soup.find("time")
fecha = time_tag["datetime"] if time_tag and time_tag.has_attr("datetime") else "No encontrado"

# ---------- Categoría ----------
cat = soup.select_one('meta[property="article:section"]')
if cat and cat.has_attr("content"):
    categoria = cat["content"]
else:
    crumb = soup.select_one('.breadcrumb a')
    categoria = crumb.get_text(strip=True) if crumb else "No encontrado"

# ---------- Contenido ----------
parrafos = soup.select("div.article-body p")
if not parrafos:
    parrafos = soup.find_all("p")
contenido = "\n".join([f"<p>{p.get_text(strip=True)}</p>" for p in parrafos])

# ---------- Imagen principal ----------
# RPP suele poner la imagen en meta[property="og:image"]
img_meta = soup.select_one('meta[property="og:image"]')
imagen = img_meta["content"] if img_meta and img_meta.has_attr("content") else ""

# ---------- Fuentes externas ----------
# Busca <link rel="stylesheet"> para importar las mismas fuentes/CSS principales
links_css = soup.find_all("link", rel="stylesheet")
fuentes = "\n".join([f'<link rel="stylesheet" href="{l["href"]}">' for l in links_css if l.has_attr("href")])

# ---------- Crear HTML propio ----------
html = f"""
<html>
<head>
<meta charset="utf-8">
<title>{titulo}</title>
{fuentes} <!-- Fuentes originales de RPP -->
<style>
body {{ font-family: Arial, sans-serif; margin: 40px; }}
h1 {{ color: #d32f2f; }}
.time, .cat {{ color: #555; font-size: 14px; }}
.img-container img {{ max-width: 100%; height: auto; margin: 20px 0; }}
</style>
</head>
<body>
<h1>{titulo}</h1>
<div class="time">Fecha: {fecha}</div>
<div class="cat">Categoría: {categoria}</div>
{"<div class='img-container'><img src='"+imagen+"' alt='Imagen principal'></div>" if imagen else ""}
<hr>
{contenido}
</body>
</html>
"""

with open("noticia_rpp_estilada.html", "w", encoding="utf-8") as f:
    f.write(html)

print("Archivo creado: noticia_rpp_estilada.html")
