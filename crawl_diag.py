"""Diagnostic crawl: saves raw HTML of the Nach index, every sefer page and every
lesson page they link to, plus sitemaps and Sefaria book shapes, for offline analysis."""
import hashlib, json, os, re, time
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

UA = "NachYomiCatalogBot/1.0 (+https://nach.adaptbeyondpain.com)"
S = requests.Session(); S.headers["User-Agent"] = UA
OUT = "diag"; os.makedirs(f"{OUT}/html", exist_ok=True)
manifest = {}
DELAY = 0.6

def get(url, delay=True):
    for attempt in range(3):
        try:
            r = S.get(url, timeout=30)
            if delay: time.sleep(DELAY)
            return r
        except Exception as e:
            print("ERR", url, e); time.sleep(3)
    return None

def save(url, r):
    h = hashlib.sha1(url.encode()).hexdigest()[:16]
    fn = f"html/{h}.html"
    if r is not None:
        open(f"{OUT}/{fn}", "w", encoding="utf-8").write(r.text)
    manifest[url] = {"file": fn, "status": r.status_code if r is not None else None,
                     "final": r.url if r is not None else None}

def site(u):
    return urlparse(u).netloc.lower().replace("www.", "") == "2mishnasaday.com"

def content_links(html, base):
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("article .entry-content") or soup.select_one("article") or soup
    out = []
    for a in root.find_all("a", href=True):
        u = urljoin(base, a["href"].strip())
        if site(u): out.append((u, a.get_text(" ", strip=True)))
    return out

robots = get("https://2mishnasaday.com/robots.txt"); save("https://2mishnasaday.com/robots.txt", robots)
idx_url = "https://2mishnasaday.com/nach-index/"
r = get(idx_url); save(idx_url, r)
sefer_links = [(u, t) for u, t in content_links(r.text, idx_url) if t]
print("sefer links", len(sefer_links))
lesson_urls = []
for u, t in sefer_links:
    rr = get(u); save(u, rr)
    if rr is None or rr.status_code != 200: print("BAD sefer", u, rr and rr.status_code); continue
    ls = content_links(rr.text, rr.url)
    print(t, u, "->", len(ls), "links")
    for lu, lt in ls:
        if lu not in manifest and lu not in lesson_urls: lesson_urls.append(lu)
print("lesson urls", len(lesson_urls))
for i, lu in enumerate(lesson_urls):
    rr = get(lu); save(lu, rr)
    if i % 100 == 0: print(i, lu, rr and rr.status_code, flush=True)

# sitemaps (listed only, not crawled)
for sm in ["https://2mishnasaday.com/wp-sitemap.xml", "https://2mishnasaday.com/sitemap_index.xml", "https://2mishnasaday.com/sitemap.xml"]:
    rr = get(sm); save(sm, rr)
    if rr is not None and rr.status_code == 200:
        for loc in re.findall(r"<loc>([^<]+)</loc>", rr.text):
            if loc.endswith(".xml") and loc not in manifest:
                r3 = get(loc); save(loc, r3)

# Sefaria shapes
books = ["Joshua","Judges","I Samuel","II Samuel","I Kings","II Kings","Isaiah","Jeremiah","Ezekiel","Hosea","Joel","Amos","Obadiah","Jonah","Micah","Nahum","Habakkuk","Zephaniah","Haggai","Zechariah","Malachi","Psalms","Proverbs","Job","Song of Songs","Ruth","Lamentations","Ecclesiastes","Esther","Daniel","Ezra","Nehemiah","I Chronicles","II Chronicles"]
shapes = {}
for b in books:
    rr = S.get("https://www.sefaria.org/api/shape/" + requests.utils.quote(b), timeout=30); time.sleep(0.3)
    try: shapes[b] = rr.json()
    except Exception: shapes[b] = {"error": rr.status_code}
json.dump(shapes, open(f"{OUT}/sefaria_shapes.json", "w"), indent=1)
json.dump(manifest, open(f"{OUT}/manifest.json", "w"), indent=1)
print("done", len(manifest))
