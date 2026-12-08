"""Diagnostic crawl (resumable): saves the main article HTML of the Nach index, every
sefer page and every lesson page, plus sitemap and Sefaria book shapes."""
import hashlib, json, os, re, sys, time
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

UA = "NachYomiCatalogBot/1.0 (+https://nach.adaptbeyondpain.com)"
S = requests.Session(); S.headers["User-Agent"] = UA
OUT = "diag"; os.makedirs(f"{OUT}/html", exist_ok=True)
MAN = f"{OUT}/manifest.json"
manifest = json.load(open(MAN)) if os.path.exists(MAN) else {}
DELAY = 0.5
START = time.time(); BUDGET = 45 * 60

def out_of_time():
    return time.time() - START > BUDGET

def get(url):
    for attempt in range(3):
        try:
            t = time.time()
            r = S.get(url, timeout=30)
            time.sleep(DELAY)
            return r
        except Exception as e:
            print("ERR", url, e, flush=True); time.sleep(3)
    return None

def slim(html):
    soup = BeautifulSoup(html, "html.parser")
    art = soup.select_one("article") or soup.select_one("main") or soup.body or soup
    title = soup.title.get_text(strip=True) if soup.title else ""
    return f"<title>{title}</title>\n" + str(art)

def save(url, r, keep_full=False):
    h = hashlib.sha1(url.encode()).hexdigest()[:16]
    fn = f"html/{h}.html"
    if r is not None:
        txt = r.text if keep_full else slim(r.text)
        open(f"{OUT}/{fn}", "w", encoding="utf-8").write(txt)
    manifest[url] = {"file": fn, "status": r.status_code if r is not None else None,
                     "final": r.url if r is not None else None}

def site(u):
    return urlparse(u).netloc.lower().replace("www.", "") == "2mishnasaday.com"

def content_links(html, base):
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("article .entry-content") or soup.select_one("article") or soup
    return [(urljoin(base, a["href"].strip()), a.get_text(" ", strip=True))
            for a in root.find_all("a", href=True) if site(urljoin(base, a["href"].strip()))]

def fetch_cached(url, keep_full=False):
    if url in manifest and manifest[url]["status"] == 200:
        return open(f"{OUT}/{manifest[url]['file']}", encoding="utf-8").read(), manifest[url]["final"]
    r = get(url); save(url, r, keep_full)
    if r is None or r.status_code != 200:
        print("BAD", url, r and r.status_code, flush=True); return None, None
    return open(f"{OUT}/{manifest[url]['file']}", encoding="utf-8").read(), r.url

try:
    fetch_cached("https://2mishnasaday.com/robots.txt", keep_full=True)
    idx = "https://2mishnasaday.com/nach-index/"
    html, final = fetch_cached(idx)
    sefer_links = [(u, t) for u, t in content_links(html, idx) if t]
    lesson_urls = []; labels = {}
    for u, t in sefer_links:
        h, f = fetch_cached(u)
        if not h: continue
        ls = content_links(h, f)
        print(t, u, "->", len(ls), flush=True)
        for lu, lt in ls:
            if lu not in lesson_urls: lesson_urls.append(lu); labels[lu] = lt
    print("lesson urls", len(lesson_urls), "already", sum(1 for u in lesson_urls if u in manifest), flush=True)
    for i, lu in enumerate(lesson_urls):
        if out_of_time(): print("time budget reached at", i, flush=True); break
        h, f = fetch_cached(lu)
        if h is None and ".mp3" not in lu:
            nums = re.sub(r"(?<=\d)\s+(?=\d)", "", labels.get(lu, ""))
            nums = re.findall(r"\d+", nums)
            base = re.sub(r"(-\d+)+/?$", "", urlparse(lu).path.rstrip("/"))
            if nums:
                alt = "https://2mishnasaday.com" + base + "-" + "-".join(nums) + "/"
                print("ALT", lu, "->", alt, flush=True)
                fetch_cached(alt)
    if not out_of_time():
        for sm in ["https://2mishnasaday.com/wp-sitemap.xml"]:
            h, f = fetch_cached(sm, keep_full=True)
            for loc in re.findall(r"<loc>([^<]+)</loc>", h or ""):
                if loc.endswith(".xml"): fetch_cached(loc, keep_full=True)
        NACH = re.compile(r"^/(yehoshua|shoftim|shmuel|melachim|yeshay|yirmiy|yechezk|hoshea|yoel|amos|ovad|yona|micha|nachum|chavak|tzef|chag|zechar|malach|tehil|mishl|iyov|shir|rus|ruth|eich|kohel|ester|daniel|ezra|nechem|divrei)", re.I)
        extra = []
        for u, e in list(manifest.items()):
            if u.endswith(".xml") and e["status"] == 200:
                for loc in re.findall(r"<loc>([^<]+)</loc>", open(f"{OUT}/{e['file']}", encoding="utf-8").read()):
                    if not loc.endswith(".xml") and NACH.match(urlparse(loc).path) and loc not in extra: extra.append(loc)
        print("sitemap nach pages", len(extra), "new", sum(1 for u in extra if u not in manifest), flush=True)
        for u in extra:
            if out_of_time(): break
            if u not in manifest: fetch_cached(u)
    if not os.path.exists(f"{OUT}/sefaria_shapes.json"):
        books = ["Joshua","Judges","I Samuel","II Samuel","I Kings","II Kings","Isaiah","Jeremiah","Ezekiel","Hosea","Joel","Amos","Obadiah","Jonah","Micah","Nahum","Habakkuk","Zephaniah","Haggai","Zechariah","Malachi","Psalms","Proverbs","Job","Song of Songs","Ruth","Lamentations","Ecclesiastes","Esther","Daniel","Ezra","Nehemiah","I Chronicles","II Chronicles"]
        shapes = {}
        for b in books:
            rr = S.get("https://www.sefaria.org/api/shape/" + requests.utils.quote(b), timeout=30); time.sleep(0.3)
            try: shapes[b] = rr.json()
            except Exception: shapes[b] = {"error": rr.status_code}
        json.dump(shapes, open(f"{OUT}/sefaria_shapes.json", "w"), indent=1)
finally:
    json.dump(manifest, open(MAN, "w"), indent=1)
    print("saved", len(manifest), flush=True)
