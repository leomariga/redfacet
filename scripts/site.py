"""Builds the documentation site in build/site from the files in docs/. Standard library only."""
import html
import json
import os
import re
import shutil

OUT = "build/site"
URL = "https://leomariga.github.io/redfacet/"
REPO = "https://github.com/leomariga/redfacet"
TAGLINE = "Ridiculously fast 3D data processing and visualization library, written in Blood"
DESCRIPTION = ("redfacet is a fast open-source library for point clouds and triangle meshes: ICP and FPFH "
               "registration, RANSAC, DBSCAN, Poisson surface reconstruction, decimation and a 3D viewer.")
# Proves ownership of the site to Google Search Console; removing it undoes the verification.
GOOGLE_VERIFICATION = "googled1cca546bc0b165c.html"
PAGES = [("index.html", "Home"), ("guide.html", "Guide"), ("api.html", "API"), ("benchmarks.html", "Benchmarks")]

ALGORITHMS = [
    ("ransac", "RANSAC plane segmentation", "Fischler & Bolles, 1981"),
    ("dbscan", "DBSCAN clustering", "Ester et al., 1996"),
    ("icp", "ICP registration", "Besl & McKay, 1992"),
    ("normals", "Normal estimation", "Hoppe et al., 1992"),
    ("farthest", "Farthest point sampling", "Eldar et al., 1997"),
    ("voxels", "Voxel downsampling", "uniform grid"),
    ("decimation", "Quadric decimation", "Garland & Heckbert, 1997"),
    ("smoothing", "Taubin smoothing", "Taubin, 1995"),
    ("global", "Global registration (FPFH + RANSAC)", "Rusu et al., 2009"),
    ("poisson", "Poisson surface reconstruction", "Kazhdan et al., 2006"),
]

STYLE = """
:root { --ink: #1f2328; --soft: #59636e; --line: #e3e6ea; --panel: #f6f8fa; --red: #cc2f49; }
* { box-sizing: border-box; }
body { margin: 0; background: #fff; color: var(--ink); font: 16px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif; }
a { color: var(--red); text-decoration: none; }
a:hover { text-decoration: underline; }
header { border-bottom: 1px solid var(--line); }
nav { display: flex; flex-wrap: wrap; gap: 20px; align-items: center; max-width: 960px; margin: 0 auto; padding: 12px 20px; }
nav a { color: var(--soft); }
nav a.on { color: var(--ink); font-weight: 600; }
nav .brand { display: flex; align-items: center; gap: 8px; margin-right: auto; color: var(--ink); font-weight: 700; }
nav .brand img { width: 44px; }
main { max-width: 960px; margin: 0 auto; padding: 24px 20px 64px; }
h1 { font-size: 2rem; line-height: 1.2; }
h2 { margin-top: 2.2em; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
h3 { margin-top: 1.8em; }
img { max-width: 100%; height: auto; }
code { background: var(--panel); border-radius: 4px; padding: 1px 5px; font-size: .88em; overflow-wrap: anywhere; }
pre { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; overflow-x: auto; }
pre code { padding: 0; overflow-wrap: normal; }
.c { color: #6e7781; } .s { color: #0a3069; } .k { color: #a40e26; }
.wide { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: .93rem; }
th, td { border-bottom: 1px solid var(--line); padding: 6px 10px; text-align: left; }
#reference li { margin: 8px 0; }
#reference li li { margin: 2px 0; color: var(--soft); }
#filter { width: 100%; font: inherit; padding: 10px 14px; border: 1px solid var(--line); border-radius: 8px; }
.hero { text-align: center; padding: 16px 0 8px; }
.hero img { width: 240px; }
.hero h1 { font-size: 3rem; margin: 0; }
.hero p { font-size: 1.3rem; color: var(--soft); max-width: 640px; margin: 8px auto 24px; text-wrap: balance; }
.button { display: inline-block; margin: 4px; padding: 10px 22px; border: 1px solid var(--red); border-radius: 8px; font-weight: 600; }
.button.main { background: var(--red); color: #fff; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
figure { margin: 0; border: 1px solid var(--line); border-radius: 10px; padding: 10px; text-align: center; }
figcaption small { display: block; color: var(--soft); }
footer { border-top: 1px solid var(--line); color: var(--soft); text-align: center; padding: 20px; font-size: .9rem; }
"""

FILTER = """
<script>
document.getElementById("filter").addEventListener("input", (event) => {
  const wanted = event.target.value.toLowerCase();
  let group = null, shown = 0;
  const close = () => { if (group) group.forEach((node) => node.hidden = wanted !== "" && shown === 0); };
  for (const node of document.getElementById("reference").children) {
    if (node.tagName === "H3") { close(); group = [node]; shown = 0; }
    else if (node.tagName === "UL" && group) {
      group.push(node);
      for (const item of node.children) {
        item.hidden = !item.textContent.toLowerCase().includes(wanted);
        if (!item.hidden) shown++;
      }
    }
  }
  close();
});
</script>
"""

WORDS = r"\b(namespace|pub|fn|let|needs|fails|provide|try|catch|if|else|for|in|match|struct|enum|true|false|assert|mut|move|while)\b"


def highlight(code, language):
    """Colours comments, strings and, in Blood, keywords."""
    comment = {"blood": r"//[^\n]*", "sh": r"(?<!\S)#[^\n]*"}.get(language)
    if not comment:
        return html.escape(code)
    keyword = WORDS if language == "blood" else r"(?!x)x"
    token = re.compile(rf'(?P<s>"(?:\\.|[^"\\\n])*")|(?P<c>{comment})|(?P<k>{keyword})')
    out, last = [], 0
    for found in token.finditer(code):
        out.append(html.escape(code[last:found.start()]))
        out.append(f'<span class="{found.lastgroup}">{html.escape(found.group())}</span>')
        last = found.end()
    out.append(html.escape(code[last:]))
    return "".join(out)


def target(link):
    """Links between documents point to the pages; other repository files to GitHub."""
    if re.match(r"(https?:|#)", link):
        return link
    name, _, anchor = link.partition("#")
    if name in ("guide.md", "api.md", "benchmarks.md"):
        return name[:-3] + ".html" + ("#" + anchor if anchor else "")
    if name.startswith("media/"):
        return link
    return f"{REPO}/blob/main/{os.path.normpath('docs/' + link)}"


def inline(text):
    codes = []

    def keep(found):
        codes.append(f"<code>{html.escape(found.group(1))}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"`([^`]*)`", keep, text)
    text = html.escape(text, quote=False)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", lambda m: f'<img src="{target(m[2])}" alt="{m[1]}">', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{target(m[2])}">{m[1]}</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m[1])], text)


def slug(text):
    return re.sub(r"[^a-z0-9_ -]", "", text.lower()).replace(" ", "-")


def markdown(text):
    """The subset of Markdown that the files in docs/ use."""
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("```"):
            end = lines.index("```", i + 1)
            out.append(f"<pre><code>{highlight(chr(10).join(lines[i + 1:end]), line[3:])}</code></pre>")
            i = end + 1
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            title = line[level:].strip()
            out.append(f'<h{level} id="{slug(title)}">{inline(title)}</h{level}>')
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([cell.strip() for cell in lines[i].strip("|").split("|")])
                i += 1
            head = "".join(f"<th>{inline(cell)}</th>" for cell in rows[0])
            body = "".join("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>" for row in rows[2:])
            out.append(f'<div class="wide"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
        elif line.startswith("- "):
            items = []  # [text, [subitems]]
            while i < len(lines) and (lines[i].startswith("- ") or lines[i].startswith("  ")):
                current = lines[i]
                if current.startswith("- "):
                    items.append([inline(current[2:].rstrip()), []])
                elif current.startswith("  - "):
                    items[-1][1].append(inline(current[4:]))
                else:
                    broken = lines[i - 1].endswith("  ")
                    items[-1][0] += ("<br>" if broken else " ") + inline(current.strip())
                i += 1
            rendered = ""
            for item, inner in items:
                nested = "<ul>" + "".join(f"<li>{x}</li>" for x in inner) + "</ul>" if inner else ""
                rendered += f"<li>{item}{nested}</li>"
            out.append(f"<ul>{rendered}</ul>")
        else:
            paragraph = []
            while i < len(lines) and lines[i].strip() and not re.match(r"(```|#|\||- )", lines[i]):
                paragraph.append(lines[i])
                i += 1
            out.append(f"<p>{inline(' '.join(paragraph))}</p>")
    return "\n".join(out)


def page(name, title, description, body):
    links = "".join(f'<a href="{href}"{" class=on" if href == name else ""}>{label}</a>' for href, label in PAGES)
    address = URL + ("" if name == "index.html" else name)
    about = {"@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": "redfacet",
             "description": DESCRIPTION, "codeRepository": REPO, "programmingLanguage": "Blood",
             "license": "https://opensource.org/license/mit"}
    data = f'<script type="application/ld+json">{json.dumps(about)}</script>' if name == "index.html" else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{address}">
<link rel="icon" href="media/logo.svg" type="image/svg+xml">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{address}">
<meta property="og:image" content="{URL}media/social.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="style.css">
{data}
</head>
<body>
<header><nav><a class="brand" href="index.html"><img src="media/logo.svg" alt="">redfacet</a>{links}<a href="{REPO}">GitHub</a></nav></header>
<main>
{body}
</main>
<footer><a href="{REPO}">redfacet</a> · MIT © Leonardo Mariga</footer>
</body>
</html>
"""


def home():
    readme = open("README.md").read()
    install = re.search(r"## 🚀 Quick start\s+```sh\n(.*?)```", readme, re.S)[1]
    example = re.search(r"And `main.blood`:\s+```blood\n(.*?)```", readme, re.S)[1]
    figures = "".join(
        f'<figure><img src="media/{key}.gif" alt="{name}, step by step" loading="lazy">'
        f"<figcaption><strong>{name}</strong><small>{source}</small></figcaption></figure>"
        for key, name, source in ALGORITHMS)
    return f"""<div class="hero">
<img src="media/logo.svg" alt="redfacet logo: a Möbius strip made of red facets">
<h1>redfacet</h1>
<p>{TAGLINE.replace("Blood", '<a href="https://github.com/anomalyco/blood">Blood</a>')}</p>
<a class="button main" href="guide.html">Get started</a><a class="button" href="{REPO}">View on GitHub</a>
</div>
<p><strong>redfacet</strong> is a 3D processing library for point clouds and triangle meshes. It has its own
<strong>viewer</strong> and implements most of the common 3D processing methods, such as:</p>
<ul>
<li>downsampling, normal estimation and outlier removal</li>
<li>RANSAC plane segmentation and DBSCAN clustering</li>
<li>ICP and FPFH global registration</li>
<li>Poisson surface reconstruction</li>
<li>mesh decimation, smoothing and subdivision</li>
</ul>
<h2 id="performance">Performance</h2>
<img src="media/performance.png" alt="Time of redfacet and other libraries in fifteen operations">
<p>Same input files, median of 5 runs, 2 virtual CPUs. Poisson reconstruction is faster but
<strong>less accurate</strong> than Open3D's. <a href="benchmarks.html">All operations, versions and method →</a></p>
<h2 id="algorithms">Algorithms, step by step</h2>
<div class="grid">{figures}</div>
<h2 id="quick-start">Quick start</h2>
<pre><code>{highlight(install.rstrip(), "sh")}</code></pre>
<pre><code>{highlight(example.rstrip(), "blood")}</code></pre>
<p>The <a href="guide.html">guide</a> has the manifest and the next steps.</p>"""


def write(name, text):
    with open(f"{OUT}/{name}", "w") as out:
        out.write(text)


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    shutil.copytree("docs/media", f"{OUT}/media")
    write("style.css", STYLE)
    write(".nojekyll", "")
    write(GOOGLE_VERIFICATION, f"google-site-verification: {GOOGLE_VERIFICATION}\n")
    write("index.html", page("index.html", "redfacet: fast 3D point cloud and mesh processing library", DESCRIPTION, home()))
    write("guide.html", page("guide.html", "Guide · redfacet",
                             "Install redfacet and process point clouds and meshes: filtering, segmentation, "
                             "registration, reconstruction and visualization.",
                             markdown(open("docs/guide.md").read())))
    api = markdown(open("docs/api.md").read())
    head, _, rest = api.partition("<h2")
    search = '<input id="filter" type="search" placeholder="Filter: icp, normals, PointCloud…" aria-label="Filter the API">'
    write("api.html", page("api.html", "API reference · redfacet", "Every public type and function of redfacet.",
                           f'{head}{search}<div id="reference"><h2{rest}</div>{FILTER}'))
    write("benchmarks.html", page("benchmarks.html", "Benchmarks · redfacet",
                                  "redfacet timed against Open3D, SciPy, trimesh, PCL, VTK and other 3D libraries.",
                                  markdown(open("docs/benchmarks.md").read())))
    urls = "".join(f"<url><loc>{URL}{'' if n == 'index.html' else n}</loc></url>" for n, _ in PAGES)
    write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')


if __name__ == "__main__":
    main()
