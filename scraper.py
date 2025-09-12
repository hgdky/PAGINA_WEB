import requests
from bs4 import BeautifulSoup

url = "https://rpp.pe/lima/actualidad/temblor-en-lima-asi-se-sintio-el-fuerte-sismo-de-magnitud-61-en-diferentes-partes-de-la-capital-noticia-1641003?ref=rpp"
res = requests.get(url)
soup = BeautifulSoup(res.text, "html.parser")

# Título
titulo = soup.find("h1").get_text(strip=True) if soup.find("h1") else "No encontrado"

# Fecha
time_tag = soup.find("time")
fecha = time_tag["datetime"] if time_tag and time_tag.has_attr("datetime") else "No encontrado"

# Categoría (buscamos en <meta> o en breadcrumbs)
cat = soup.select_one('meta[property="article:section"]')
if cat and cat.has_attr("content"):
    categoria = cat["content"]
else:
    crumb = soup.select_one('.breadcrumb a')
    categoria = crumb.get_text(strip=True) if crumb else "No encontrado"

# Contenido
parrafos = soup.select("div.article-body p")
if not parrafos:
    parrafos = soup.find_all("p")
contenido = "\n".join([f"<p>{p.get_text(strip=True)}</p>" for p in parrafos])

# Crear HTML propio
html = f"""
<html>
<head>
<meta charset="utf-8">
<title>{titulo}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 40px; }}
h1 {{ color: #d32f2f; }}
.time, .cat {{ color: #555; font-size: 14px; }}
</style>
</head>
<body>
<h1>{titulo}</h1>
<div class="time">Fecha: {fecha}</div>
<div class="cat">Categoría: {categoria}</div>
<hr>
{contenido}
</body>
</html>
"""

with open("noticia_rpp_estilada.html", "w", encoding="utf-8") as f:
    f.write(html)

print("Archivo creado: noticia_rpp_estilada.html")

with open("index.html", "w", encoding="utf-8") as f:
    f.write(html)
