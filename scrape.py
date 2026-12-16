"""Build nach_catalog.json from 2mishnasaday.com's Nach Yomi pages.

How the source site is laid out (checked Dec 2026):
  /nach-index/            one link per sefer (Nevi'im table, then Ketuvim table)
  /<sefer>/               optional intro audio, then a table of links such as
                          "Perek 1: 1 - 4", one per daily lesson page
  /<sefer>-<ch>-<v>-<v>/  one lesson: heading "Perek 1 Pesukim 1 - 4" and an
                          audio player with the lesson's mp3

The site's own link labels and page addresses have typos (stray spaces, wrong
numbers), so every lesson's chapter and verses are checked three ways (link
label, the lesson page's heading, the page address) and against the verse
counts Sefaria publishes, and each lesson must start where the one before it
ended. Anything that can't be settled is listed in scrape_report.txt.

Run by .github/workflows/scrape_nach.yml. What each lesson page said is kept
in lesson_pages.json, so a run reads the index, the sefer pages, the sitemap,
any new lesson pages, and a rotating batch of older pages to catch fixes on the
site. The site's robots.txt asks for 10 seconds between requests, so that's
the pace. If anything important fails, nothing is saved over the current list.
"""
import json
import os
import re
import signal
import sys
import time
from datetime import date
from urllib.parse import urljoin, urlparse, quote

import requests
from bs4 import BeautifulSoup

INDEX_URL = "https://2mishnasaday.com/nach-index/"
SITEMAP_URL = "https://2mishnasaday.com/wp-sitemap.xml"
SITE_HOST = "2mishnasaday.com"
USER_AGENT = "NachYomiCatalogBot/1.0 (+https://nach.adaptbeyondpain.com)"
DELAY_SECONDS = 10           # the site's robots.txt asks for Crawl-delay: 10
CATALOG_FILE = "nach_catalog.json"
PAGES_FILE = "lesson_pages.json"   # what each lesson page said last time we read it
REPORT_FILE = "scrape_report.txt"
# Older lesson pages re-read each run (150 is about 25 minutes). The daily
# scheduled run reads fewer, so it stays short and light on the site.
REFRESH_PER_RUN = int(os.environ.get("NACH_REFRESH_PER_RUN") or 150)
TIME_BUDGET = 80 * 60        # stop reading pages after this many seconds
REFRESH_MINUTES = 35         # re-read older pages only this long, so new lessons always get the rest
START = time.time()
TODAY = date.today().isoformat()
# For offline testing only: a folder of saved pages with a manifest.json
HTML_CACHE = os.environ.get("NACH_HTML_CACHE", "")

# Tanach order. (id slug, display name, Sefaria name, words that identify it)
BOOKS = [
    ("yehoshua", "Yehoshua", "Joshua", ["yehoshua", "joshua"]),
    ("shoftim", "Shoftim", "Judges", ["shoftim", "judges"]),
    ("shmuel-1", "Shmuel I", "I Samuel", ["shmuel-i", "shmuel i", "shemuel 1", "shmuel 1", "shemuel-1", "shmuel-1"]),
    ("shmuel-2", "Shmuel II", "II Samuel", ["shmuel-ii", "shmuel ii", "shemuel 2", "shmuel 2", "shemuel-2", "shmuel-2"]),
    ("melachim-1", "Melachim I", "I Kings", ["melachim-i", "melachim i", "melachim 1", "melachim-1"]),
    ("melachim-2", "Melachim II", "II Kings", ["melachim-ii", "melachim ii", "melachim 2", "melachim-2"]),
    ("yeshayahu", "Yeshayahu", "Isaiah", ["yeshayahu", "yeshaya", "isaiah"]),
    ("yirmiyahu", "Yirmiyahu", "Jeremiah", ["yirmiyahu", "yirmiya", "jeremiah"]),
    ("yechezkel", "Yechezkel", "Ezekiel", ["yechezkel", "yehezkel", "ezekiel"]),
    ("hoshea", "Hoshea", "Hosea", ["hoshea", "hosea"]),
    ("yoel", "Yoel", "Joel", ["yoel", "joel"]),
    ("amos", "Amos", "Amos", ["amos"]),
    ("ovadia", "Ovadia", "Obadiah", ["ovadia", "ovadiah", "obadiah"]),
    ("yona", "Yona", "Jonah", ["yona", "yonah", "jonah"]),
    ("micha", "Micha", "Micah", ["micha", "micah"]),
    ("nachum", "Nachum", "Nahum", ["nachum", "nahum"]),
    ("chavakuk", "Chavakuk", "Habakkuk", ["chabakkuk", "chavakuk", "habakkuk"]),
    ("tzefania", "Tzefania", "Zephaniah", ["tzephania", "tzefania", "zephaniah"]),
    ("chagai", "Chagai", "Haggai", ["chaggai", "chagai", "haggai"]),
    ("zecharia", "Zecharia", "Zechariah", ["zechariah", "zecharia", "zecharya"]),
    ("malachi", "Malachi", "Malachi", ["malachi"]),
    ("tehillim", "Tehillim", "Psalms", ["tehillim", "tehilim", "psalms"]),
    ("mishlei", "Mishlei", "Proverbs", ["mishlei", "proverbs"]),
    ("iyov", "Iyov", "Job", ["iyov", "job"]),
    ("shir-hashirim", "Shir HaShirim", "Song of Songs", ["shir hashirim", "shir-hashirim", "song of songs"]),
    ("rus", "Rus", "Ruth", ["rus", "ruth"]),
    ("eicha", "Eicha", "Lamentations", ["eicha", "lamentations"]),
    ("koheles", "Koheles", "Ecclesiastes", ["koheles", "kohelet", "ecclesiastes"]),
    ("esther", "Esther", "Esther", ["esther"]),
    ("daniel", "Daniel", "Daniel", ["daniel"]),
    ("ezra", "Ezra", "Ezra", ["ezra"]),
    ("nechemia", "Nechemia", "Nehemiah", ["nechemia", "nehemiah"]),
    ("divrei-hayamim-1", "Divrei HaYamim I", "I Chronicles", ["divrei hayamim 1", "divrei hayamim i", "divrei-hayamim-i"]),
    ("divrei-hayamim-2", "Divrei HaYamim II", "II Chronicles", ["divrei hayamim 2", "divrei hayamim ii", "divrei-hayamim-ii"]),
]
BOOK_ORDER = {b[0]: i for i, b in enumerate(BOOKS)}

session = requests.Session()
session.headers["User-Agent"] = USER_AGENT
warnings = []


def warn(msg):
    warnings.append(msg)
    print("WARNING:", msg, flush=True)


# ---------------------------------------------------------------- fetching
_cache_manifest = None


def fetch(url):
    """Return (html, final_url); (None, "missing") if the page doesn't exist;
    (None, None) if it couldn't be read."""
    global _cache_manifest
    if HTML_CACHE:
        if _cache_manifest is None:
            _cache_manifest = json.load(open(os.path.join(HTML_CACHE, "manifest.json")))
        entry = _cache_manifest.get(url)
        if entry and entry.get("status") in (404, 410):
            return None, "missing"
        if not entry or entry.get("status") != 200:
            return None, None
        return open(os.path.join(HTML_CACHE, entry["file"]), encoding="utf-8").read(), entry["final"]
    if on_site(url):  # skip the http/www redirect: one request per page
        p = urlparse(url)
        url = "https://" + SITE_HOST + p.path + ("?" + p.query if p.query else "")
    for attempt in range(4):
        try:
            r = session.get(url, timeout=30)
            time.sleep(DELAY_SECONDS)
            if r.status_code == 200:
                return r.text, r.url
            if r.status_code in (404, 410):
                return None, "missing"
        except requests.RequestException as e:
            print(f"retry {url}: {e}", flush=True)
        time.sleep(5 * (attempt + 1))
    return None, None


def on_site(url):
    host = urlparse(url).netloc.lower()
    return host == SITE_HOST or host.endswith("." + SITE_HOST)


def canonical_page(url):
    """Same page whatever the http/www/case variant, for de-duplication."""
    p = urlparse(url)
    return p.path.lower().rstrip("/")


def clean_mp3(url):
    """Use https on the site's main host so iPhones don't block the audio."""
    p = urlparse(url)
    if on_site(url):
        return "https://" + SITE_HOST + p.path
    return url


def content_root(soup):
    return (soup.select_one("article .entry-content") or soup.select_one("article")
            or soup.select_one("main") or soup)


def audio_sources(node, base):
    found = []
    for audio in node.find_all("audio"):
        for src in [audio.get("src")] + [s.get("src") for s in audio.find_all("source")]:
            if src and ".mp3" in src.lower():
                found.append(urljoin(base, src.split("?")[0].strip()))
    for a in node.find_all("a", href=True):
        if ".mp3" in a["href"].lower():
            found.append(urljoin(base, a["href"].split("?")[0].strip()))
    out = []
    for u in found:
        if u.lower() not in [x.lower() for x in out]:
            out.append(u)
    return out


# ---------------------------------------------------------------- refs
DASH = r"[-‐-―−]"


def parse_range(text):
    """'Perek 9:1 1 - 14' -> (9, 11, 9, 14). Handles stray spaces, a missing
    end verse, ranges across chapters ('3:20 - 4:5') and whole chapters."""
    if not text:
        return None
    t = text.replace("\xa0", " ")
    t = re.sub(r"(?i)\b(perakim|perek|chapters?|pesukim|pasuk|verses?)\b", " ", t)
    if ":" in t:  # "9:1 1 - 14" -> "9:11 - 14"; without a colon the space separates perek and pasuk
        t = re.sub(r"(?<=\d)\s+(?=\d)", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    m = re.search(rf"(\d+)\s*:\s*(\d+)\s*{DASH}\s*(\d+)\s*:\s*(\d+)", t)
    if m:
        return tuple(int(x) for x in m.groups())
    m = re.search(rf"(\d+)\s*:\s*(\d+)\s*(?:{DASH}\s*(\d+))?", t)
    if m:
        c, a, b = m.groups()
        return (int(c), int(a), int(c), int(b or a))
    # lesson page heading style: "1 11 - 14" (chapter, then verses)
    m = re.search(rf"^(\d+)\s+(\d+)\s*(?:{DASH}\s*(\d+))?$", t)
    if m:
        c, a, b = m.groups()
        return (int(c), int(a), int(c), int(b or a))
    m = re.search(rf"^(\d+)(?:\s*{DASH}\s*(\d+))?$", t)
    if m:  # whole chapter(s), verses filled in later
        c1, c2 = m.groups()
        return (int(c1), 1, int(c2 or c1), None)
    return None


def parse_slug(url):
    """'/yehoshua-19-39-31/' -> (19, 39, 19, 31) (may be a typo; only a fallback)."""
    path = urlparse(url).path.strip("/").lower()
    nums = re.findall(r"(?:^|-)(\d+)(?=-|$)", path)
    nums = [int(n) for n in nums]
    if len(nums) >= 3:
        return (nums[-3], nums[-2], nums[-3], nums[-1])
    if len(nums) == 2:
        return (nums[0], nums[1], nums[0], nums[1])
    return None


def fmt_ref(book_sefaria, r):
    c1, v1, c2, v2 = r
    if c1 == c2:
        return f"{book_sefaria} {c1}:{v1}" if v1 == v2 else f"{book_sefaria} {c1}:{v1}-{v2}"
    return f"{book_sefaria} {c1}:{v1}-{c2}:{v2}"


def fmt_title(display, r):
    c1, v1, c2, v2 = r
    if c1 == c2:
        return f"{display} {c1}:{v1}" if v1 == v2 else f"{display} {c1}:{v1}–{v2}"
    return f"{display} {c1}:{v1}–{c2}:{v2}"


def fmt_id(slug, r):
    c1, v1, c2, v2 = r
    if c1 == c2:
        return f"{slug}-{c1}-{v1}" if v1 == v2 else f"{slug}-{c1}-{v1}-{v2}"
    return f"{slug}-{c1}-{v1}-{c2}-{v2}"


_shapes = {}


def verse_counts(book_sefaria):
    """List of verse counts per chapter, from Sefaria. None if unavailable."""
    if book_sefaria in _shapes:
        return _shapes[book_sefaria]
    counts = None
    local = os.environ.get("SEFARIA_SHAPES_FILE")
    try:
        if local:
            data = json.load(open(local)).get(book_sefaria)
        else:
            for attempt in range(3):
                try:
                    r = session.get("https://www.sefaria.org/api/shape/" + quote(book_sefaria), timeout=30)
                    data = r.json()
                    break
                except (requests.RequestException, ValueError):
                    if attempt == 2:
                        raise
                    time.sleep(5 * (attempt + 1))
            time.sleep(0.2)
        if isinstance(data, list):
            data = data[0]
        if isinstance(data, dict) and isinstance(data.get("chapters"), list):
            counts = [int(x) for x in data["chapters"]]
    except Exception as e:  # noqa: BLE001
        warn(f"Could not read Sefaria verse counts for {book_sefaria}: {e}")
    _shapes[book_sefaria] = counts
    return counts


def fits(r, counts):
    if r is None:
        return False
    c1, v1, c2, v2 = r
    if v2 is None:
        return False  # whole-chapter lesson we couldn't size
    if not (c1 >= 1 and c2 >= c1 and v1 >= 1 and v2 >= 1):
        return False
    if c1 == c2 and v2 < v1:
        return False
    if counts is None:
        return True
    return c2 <= len(counts) and v1 <= counts[c1 - 1] and v2 <= counts[c2 - 1]


def complete(r, counts):
    """Fill the end verse of a whole-chapter lesson."""
    c1, v1, c2, v2 = r
    if v2 is None and counts and 1 <= c2 <= len(counts):
        v2 = counts[c2 - 1]
    return (c1, v1, c2, v2)


def site_follows(prev, r):
    """Does r start right after prev, in the site's numbering (perek lengths unknown)?"""
    if prev is None:
        return (r[0], r[1]) == (1, 1)
    return (r[0], r[1]) == (prev[2], prev[3] + 1) or (r[0], r[1]) == (prev[2] + 1, 1)


def numbering_map(display, lessons, counts):
    """Return a function turning a site range into Sefaria's numbering.

    The site sometimes divides perakim differently from Sefaria (for example
    it ends Yirmiyahu 30 one pasuk later and starts 31 one pasuk later). Where
    the site's perek lengths differ from Sefaria's but the totals line up again
    in the next perek, pesukim are counted through that stretch. Where a
    perek is one or two pesukim shorter or longer and never lines up again
    (pesukim some editions leave out), the numbers are kept and the last lesson
    of the perek gets the rest of Sefaria's perek. Bigger differences mean a
    lesson is missing from the site and are reported as a gap."""
    if not counts:
        return lambda r: r
    site_len = {}
    for l in lessons:
        c1, v1, c2, v2 = l["site"]
        if c1 == c2:
            site_len[c1] = max(site_len.get(c1, 0), v2)
        else:
            site_len[c2] = max(site_len.get(c2, 0), v2)
    n = len(counts)
    size = {c: site_len.get(c, counts[c - 1]) for c in range(1, n + 1)}
    # Only trust a site length when the site has its next perek too (so the
    # last lesson of the perek isn't simply missing).
    for c in range(1, n + 1):
        if c not in site_len or (c < n and c + 1 not in site_len):
            size[c] = counts[c - 1]
    blocks = {}   # chapter -> ("linear", first_chapter, last_chapter) | ("clamp",)
    c = 1
    while c <= n:
        if size[c] == counts[c - 1]:
            c += 1
            continue
        diff, end = 0, None
        for k in range(c, min(c + 2, n + 1)):
            diff += size[k] - counts[k - 1]
            if diff == 0:
                end = k
                break
        if end is not None:
            for k in range(c, end + 1):
                blocks[k] = ("linear", c, end)
            warn(f"{display} {c}-{end}: the site divides these perakim differently from Sefaria "
                 f"(site lengths {[size[k] for k in range(c, end + 1)]}, Sefaria "
                 f"{counts[c - 1:end]}); pesukim counted through so the text matches the audio")
            c = end + 1
        elif abs(size[c] - counts[c - 1]) > 2:
            # Too big to be a numbering difference: a lesson is missing from
            # the site, which the gap check reports. Keep Sefaria's numbering.
            size[c] = counts[c - 1]
            c += 1
        else:
            blocks[c] = ("clamp",)
            warn(f"{display} {c}: the site has {size[c]} pesukim, Sefaria has {counts[c - 1]}; "
                 f"kept the site's numbers" + (" and gave the last lesson the rest of the perek"
                                               if size[c] < counts[c - 1] else ""))
            c += 1

    def point(ch, v, is_end):
        b = blocks.get(ch)
        if b is None:
            return (ch, v)
        if b[0] == "clamp":
            if is_end and v >= size[ch]:
                return (ch, counts[ch - 1])
            return (ch, min(v, counts[ch - 1]))
        first = b[1]
        pos = sum(size[k] for k in range(first, ch)) + v
        k = first
        while k <= b[2] and pos > counts[k - 1]:
            pos -= counts[k - 1]
            k += 1
        return (k, pos) if k <= b[2] else (b[2], counts[b[2] - 1])

    def convert(r):
        a = point(r[0], r[1], False)
        z = point(r[2], r[3], True)
        return (a[0], a[1], z[0], z[1])
    return convert


def next_start(prev, counts):
    """(chapter, verse) right after the end of range prev."""
    pc, pv = prev[2], prev[3]
    if counts and pc <= len(counts) and pv >= counts[pc - 1]:
        return (pc + 1, 1)
    return (pc, pv + 1)


def starts_after(r, point):
    """Does range r start strictly after (chapter, verse) point?"""
    return (r[0], r[1]) > tuple(point[:2])


def fmt_span(a, r):
    return f"{a[0]}:{a[1]} up to {r[0]}:{r[1]}"


# ---------------------------------------------------------------- the site
def identify_book(*texts):
    hay = " ".join(t for t in texts if t).lower()
    hay = re.sub(r"https?://[^/]+/", " ", hay)
    hay = re.sub(r"[_/]+", " ", hay)
    best = None
    for slug, display, sef, words in BOOKS:
        for w in words:
            if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", hay):
                if best is None or len(w) > best[1]:
                    best = (slug, len(w))
    return best[0] if best else None


# If 2mishnasaday.com can't be reached at all, wait this many minutes and try
# again, up to INDEX_WAIT_ROUNDS times, before giving up. A short outage then
# passes without a failed run; a long one still fails, and the app keeps its list.
INDEX_WAIT_MINUTES = 5
INDEX_WAIT_ROUNDS = 2


def read_index():
    html, final = fetch(INDEX_URL)
    for round_ in range(INDEX_WAIT_ROUNDS):
        if html or final == "missing" or HTML_CACHE:
            break
        print(f"Couldn't read the Nach index page; waiting {INDEX_WAIT_MINUTES} minutes "
              f"and trying again ({round_ + 1} of {INDEX_WAIT_ROUNDS})", flush=True)
        time.sleep(INDEX_WAIT_MINUTES * 60)
        html, final = fetch(INDEX_URL)
    if not html:
        stop("couldn't load the Nach index page. Try again later.")
    soup = BeautifulSoup(html, "html.parser")
    root = content_root(soup)
    intro = audio_sources(root, final)
    sefarim, seen = [], set()
    for a in root.find_all("a", href=True):
        url = urljoin(final, a["href"].strip())
        text = a.get_text(" ", strip=True)
        if not on_site(url) or ".mp3" in url.lower() or not text:
            continue
        slug = identify_book(text, url)
        if not slug:
            warn(f"Index link not recognised as a sefer: {text} ({url})")
            continue
        if slug in seen:
            continue
        seen.add(slug)
        sefarim.append((slug, url))
    return intro, sefarim


def read_sefer_page(url, required=True):
    html, final = fetch(url)
    if not html:
        if required:
            stop(f"couldn't load the sefer page {url}. Try again later.")
        return [], []
    root = content_root(BeautifulSoup(html, "html.parser"))
    intros = audio_sources(root, final)
    links, seen = [], set()
    for a in root.find_all("a", href=True):
        href = urljoin(final, a["href"].strip())
        if not on_site(href) or ".mp3" in href.lower():
            continue
        key = canonical_page(href)
        if key in seen:
            continue
        seen.add(key)
        links.append((href, a.get_text(" ", strip=True)))
    return intros, links


def read_lesson_page(url):
    """What a lesson page says; {"missing": True} if it doesn't exist; None if
    it couldn't be read."""
    html, final = fetch(url)
    if not html:
        return {"missing": True} if final == "missing" else None
    soup = BeautifulSoup(html, "html.parser")
    root = content_root(soup)
    h1 = soup.select_one("article h1, h1.entry-title")
    heading = ""
    for tag in root.find_all(["strong", "b", "h2", "h3", "p"]):
        txt = tag.get_text(" ", strip=True)
        if re.search(r"(?i)\bperek\b", txt) and re.search(r"\d", txt):
            heading = txt
            break
    mp3s = audio_sources(root, final)
    return {"h1": h1.get_text(" ", strip=True) if h1 else "", "heading": heading, "mp3s": mp3s}


def read_sitemap():
    """Every page address the site's WordPress sitemap lists. Some lessons are
    missing from the sefer pages, or linked there under a wrong address."""
    html, _ = fetch(SITEMAP_URL)
    if not html:
        return None
    pages = []
    for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", html):
        if not loc.endswith(".xml") or "posts-" not in loc:
            continue  # only the post and page lists, not tags or users
        sub, _ = fetch(loc)
        if not sub:
            return None
        for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sub):
            if on_site(u) and not u.endswith(".xml"):
                pages.append(u)
    return pages


def slug_prefix(url):
    """'/amos-2-6-8/' -> 'amos'; '/melachim-ii-11-3-6/' -> 'melachim-ii'."""
    return re.sub(r"(-\d+)+$", "", canonical_page(url).strip("/"))


def trim(r, taken, counts):
    """The part of range r that no range in taken covers, as long as that part
    is one stretch at r's start or end. None if nothing is left."""
    for t in sorted(taken):
        if not overlaps(r, t):
            continue
        if (t[0], t[1]) > (r[0], r[1]):      # t starts inside r: keep r's start
            c, v = t[0], t[1] - 1
            if v < 1:
                c -= 1
                v = counts[c - 1] if counts and 0 < c <= len(counts) else 0
            if (c, v) < (r[0], r[1]):
                return None
            r = (r[0], r[1], c, v)
        else:                                 # t covers r's start: keep r's end
            ns = next_start(t, counts)
            if ns > (r[2], r[3]):
                return None
            r = ns + (r[2], r[3])
    return r


def agreement(rd, reads, mp3):
    """How many sources back a reading: the link label, page heading, page
    title and page address that say the same range, plus the audio file's
    name when its digits spell that range (e.g. Yir21015 for 2:10-15)."""
    n = sum(x[1] == rd[1] for x in reads)
    digits = re.sub(r"\D", "", urlparse(mp3).path.rsplit("/", 1)[-1])
    c1, v1, c2, v2 = rd[1]
    if digits and digits in (f"{c1}{v1}{v2}", f"{c1}{v1}{c2}{v2}", f"{c1}{v1}"):
        n += 1
    return n


def overlaps(a, b):
    return not ((a[2], a[3]) < (b[0], b[1]) or (b[2], b[3]) < (a[0], a[1]))


def check_request(method, url, **kw):
    """One request for the final check, tried up to three times when the
    connection fails or the server has a passing error (5xx). Requests to
    2mishnasaday.com keep the site's 10-second Crawl-delay between them."""
    pause = DELAY_SECONDS if on_site(url) else 5
    r = None
    for attempt in range(3):
        if attempt:
            time.sleep(pause * attempt)
        try:
            r = session.request(method, url, timeout=30, **kw)
            if r.status_code < 500:
                return r
        except requests.RequestException as e:
            print(f"retry {url}: {e}", flush=True)
    return r


def audio_opens(url):
    r = check_request("HEAD", url, allow_redirects=True)
    if r is not None and r.status_code in (403, 405, 501):
        # Some servers don't answer HEAD; ask for the first byte instead.
        if on_site(url):
            time.sleep(DELAY_SECONDS)
        r = check_request("GET", url, allow_redirects=True, stream=True,
                          headers={"Range": "bytes=0-0"})
        if r is not None:
            r.close()
    return (r is not None and r.status_code in (200, 206)
            and "html" not in r.headers.get("Content-Type", ""))


def spot_check(catalog):
    """Open a sample of the finished list the way the app will: the Sefaria
    text and the audio of the first and last lesson of each sefer, and one
    introduction per sefer. Returns the problems found."""
    if HTML_CACHE:
        return []
    by_sefer = {}
    for e in catalog:
        by_sefer.setdefault(e["sefer"], []).append(e)
    sample = []
    for items in by_sefer.values():
        lessons = [e for e in items if e["sefariaRef"]]
        sample += [e for e in items if not e["sefariaRef"]][:1]
        sample += lessons[:1] + lessons[-1:]
    problems = []
    for e in sample:
        if time.time() - START > 100 * 60:
            stop("ran out of time during the final check. Run it again; it picks up where it stopped.")
        if e["sefariaRef"]:
            try:
                r = check_request("GET", "https://www.sefaria.org/api/v3/texts/" + quote(e["sefariaRef"])
                                  + "?version=hebrew&return_format=text_only")
                versions = (r.json().get("versions") or []) if r is not None and r.status_code == 200 else []
                ok = bool(versions and versions[0].get("text"))
            except ValueError:
                ok = False
            time.sleep(0.2)
            if not ok:
                problems.append(f"Sefaria returned no text for {e['sefariaRef']} ({e['title']})")
        ok = audio_opens(e["mp3Url"])
        time.sleep(DELAY_SECONDS)
        if not ok:
            problems.append(f"Audio didn't open: {e['mp3Url']} ({e['title']})")
    print(f"Spot check: opened {len(sample)} lessons and introductions, {len(problems)} problems", flush=True)
    return problems


# ---------------------------------------------------------------- main
def load_json_list_or_dict(path, kind):
    try:
        data = json.load(open(path, encoding="utf-8"))
        return data if isinstance(data, kind) else kind()
    except (OSError, ValueError):
        return kind()

known_pages, pages_now = {}, {}


def write_json(path, data, indent):
    """Write to a temporary file first, so a cut-short run never leaves half a file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def save_pages():
    merged = dict(known_pages)
    merged.update(pages_now)
    if not merged:  # nothing loaded yet; leave the saved pages alone
        return
    write_json(PAGES_FILE, dict(sorted(merged.items())), 0)


def stop(reason):
    """Give up without touching nach_catalog.json, keeping the pages read so far."""
    if not HTML_CACHE:
        save_pages()
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write(f"NOT SAVED: {reason}\nThe app still has the previous lesson list.\n")
        f.write(f"{len(warnings)} notes:\n" + "\n".join(warnings) + "\n")
    sys.exit(f"Not saving: {reason}")


def main():
    global known_pages
    previous = load_json_list_or_dict(CATALOG_FILE, list)
    known_pages = load_json_list_or_dict(PAGES_FILE, dict)
    # Re-read the pages checked longest ago, a batch per run.
    # (not ones already read today, so a run that resumes reads new pages first)
    due = set(sorted((k for k in known_pages if known_pages[k].get("checked", "") < TODAY),
                     key=lambda k: (known_pages[k].get("checked", ""), k))[:REFRESH_PER_RUN])
    # Pages that said "not found" are checked every run, in case the site fixed them.
    due |= {k for k, v in known_pages.items() if v.get("missing") and v.get("checked", "") < TODAY}
    missing_now = set()
    unreadable = set()  # pages that wouldn't load and aren't in the cache
    book_info = {b[0]: b for b in BOOKS}

    nach_intro, sefarim = read_index()
    print(f"Index lists {len(sefarim)} sefarim", flush=True)
    catalog, used_ids, used_mp3 = [], set(), set()

    def add(entry):
        if entry["mp3Url"].lower() in used_mp3:
            warn(f"Same audio used twice, skipped second: {entry['title']} {entry['mp3Url']}")
            return
        base, n = entry["id"], 2
        while entry["id"] in used_ids:
            entry["id"] = f"{base}-{n}"
            n += 1
        used_ids.add(entry["id"])
        used_mp3.add(entry["mp3Url"].lower())
        catalog.append(entry)

    def get_page(href):
        key = canonical_page(href)
        if key in missing_now:
            return None
        if key in pages_now:
            return pages_now[key]
        cached = known_pages.get(key)
        elapsed = time.time() - START
        out_of_time = elapsed > TIME_BUDGET
        # Re-reading older pages stops after REFRESH_MINUTES, so a run that
        # refreshes a lot still has time left for lessons the site just added.
        refresh_over = elapsed > REFRESH_MINUTES * 60
        if cached is not None and (key not in due or out_of_time or refresh_over):
            page = cached
        elif out_of_time and not HTML_CACHE:
            stop("ran out of time reading new lesson pages. Run it again; it picks up where it stopped.")
        else:
            page = read_lesson_page(href)
            if page is None:
                page = cached  # couldn't read it just now; keep what it said before
                if page is None:
                    unreadable.add(key)
                    return None
            elif cached and cached.get("mp3s") and not page.get("mp3s") and not page.get("missing"):
                warn(f"{href} no longer shows an audio player; kept the audio it had before")
                page = cached
            elif cached and cached.get("mp3s") and page.get("missing"):
                # Possibly a brief outage or a moved page: keep the lesson, try again next run.
                warn(f"{href} now says page not found; kept the lesson as it was and will check again")
                page = cached
            else:
                page["checked"] = TODAY
        if page:
            pages_now[key] = page
            unreadable.discard(key)  # it loaded on a later try
        if not page or page.get("missing"):
            missing_now.add(key)
            return None
        return page

    # Read every sefer page and the lesson pages it links to.
    books = {}  # slug -> {"intros": [...], "links": [(href, label, from_sitemap)]}
    prefix_votes = {}  # address prefix -> {book slug: lessons that loaded}
    linked = set()
    for slug, url in sefarim:
        intros, links = read_sefer_page(url)
        books[slug] = {"intros": intros, "links": [(h, t, False) for h, t in links]}
        print(f"{book_info[slug][1]}: {len(links)} lesson links, {len(intros)} intro audio", flush=True)
        for href, _ in links:
            linked.add(canonical_page(href))
            page = get_page(href)
            if page and page["mp3s"]:
                votes = prefix_votes.setdefault(slug_prefix(href), {})
                votes[slug] = votes.get(slug, 0) + 1

    # Add lesson pages that only the sitemap knows about. Each address is
    # matched to a sefer by how that sefer's working links are named.
    on_sefer_pages = set(linked)
    sitemap = read_sitemap()
    if sitemap is None:
        stop("couldn't read the site's sitemap, which is needed to find lessons the sefer pages miss. Try again later.")
    print(f"Sitemap lists {len(sitemap)} pages", flush=True)
    for u in sitemap:
        key = canonical_page(u)
        if key in linked or not re.search(r"\d|intro", key):
            continue
        prefix = slug_prefix(u)
        votes = prefix_votes.get(prefix)
        slug = max(votes, key=votes.get) if votes else identify_book(prefix.replace("-", " "))
        if not slug:
            continue
        linked.add(key)
        books.setdefault(slug, {"intros": None, "links": []})["links"].append((u, "", True))
    # A sefer missing from the index but with lessons on the site: use its own
    # page for the introduction if the sitemap has one.
    for slug, b in books.items():
        if b["intros"] is None:
            b["intros"] = []
            words = book_info[slug][3]
            for u in sitemap:
                if canonical_page(u).strip("/") in [w.replace(" ", "-") for w in words]:
                    b["intros"], _ = read_sefer_page(u, required=False)
                    break
            warn(f"{book_info[slug][1]} isn't on the site's index; included its "
                 f"{len(b['links'])} lessons found in the sitemap")

    unfinished = []  # sefarim whose recordings don't reach the end yet
    for bi, slug in enumerate(sorted(books, key=BOOK_ORDER.get)):
        _, display, sefaria_name, words = book_info[slug]
        counts = verse_counts(sefaria_name)
        if not counts:
            stop(f"couldn't get {sefaria_name}'s perek sizes from Sefaria. Try again later.")
        intros, links = books[slug]["intros"], books[slug]["links"]

        lessons, mid_intros = [], []
        for href, label, from_sitemap in links:
            page = get_page(href)
            if not page:
                if not from_sitemap:
                    warn(f"{display}: link to a missing page {href} ({label})")
                continue
            if not page["mp3s"]:
                if not from_sitemap:
                    warn(f"{display}: no audio on {href} ({label})")
                continue
            owner = identify_book(re.sub(r"\d.*$", "", page["h1"]))  # book name before the numbers
            if owner and owner != slug:
                if not from_sitemap:
                    warn(f"{display}: the link for '{label}' opens a {book_info[owner][1]} page "
                         f"({href}); left out")
                continue
            words_here = " ".join((label, page["heading"], page["h1"]))
            if re.search(r"(?i)\bintro", words_here):
                m = re.search(r"(?i)perek\s*(\d+)", words_here)
                if m:  # an introduction partway through the sefer
                    mid_intros.append((int(m.group(1)), href, page))
                    continue
            readings = []  # (source, raw range) in order of trust
            for source, r in (("label", parse_range(label)),
                              ("heading", parse_range(page["heading"])),
                              ("title", parse_range(re.sub(r"(?i)^.*?(?=\d)", "", page["h1"]))),
                              ("address", parse_slug(href))):
                if r is not None and complete(r, counts)[3] is not None:
                    readings.append((source, complete(r, counts)))
            if not readings:
                if not from_sitemap:
                    warn(f"{display}: can't work out the pesukim for {href} (label '{label}', heading '{page['heading']}')")
                continue
            if len(page["mp3s"]) > 1:
                warn(f"{display}: {len(page['mp3s'])} audio files on {href}, using the first")
            lessons.append({"href": href, "label": label, "page": page, "readings": readings,
                            "extra": from_sitemap})

        # Intro audio: the general Nach intro goes first in the first sefer. An
        # introduction to a later perek is placed before that perek instead.
        mid_mp3 = {clean_mp3(p["mp3s"][0]).lower() for _, _, p in mid_intros}
        intro_audio = ([("nach-yomi-intro", "Introduction to Nach Yomi", m) for m in nach_intro]
                       if bi == 0 else [])
        intros = [m for m in intros if clean_mp3(m).lower() not in mid_mp3]
        for i, m in enumerate(intros):
            suffix = "" if len(intros) == 1 else f" (part {i + 1})"
            name = "Trei Asar" if re.search(r"(?i)trei.?asar", m) else display
            intro_audio.append((f"{slug}-intro" + ("" if i == 0 else f"-{i + 1}"),
                                f"Introduction to {name}{suffix}", m))
        for iid, ititle, m in intro_audio:
            add({"id": iid, "sefer": display, "title": ititle, "sefariaRef": "",
                 "mp3Url": clean_mp3(m)})

        # 1. Settle each lesson in the site's own numbering. Where the link label,
        #    page heading, page title and page address disagree (typos), take the
        #    reading that starts right where the lesson before it ended.
        extras = [l for l in lessons if l["extra"]]
        for l in extras:  # no link label: most-agreed reading first
            reads, mp3 = l["readings"], l["page"]["mp3s"][0]
            l["readings"] = sorted(reads, key=lambda rd: -agreement(rd, reads, mp3))
        lessons = [l for l in lessons if not l["extra"]]
        if not lessons:  # a sefer the site only lists in its sitemap
            lessons, extras = extras, []
        lessons.sort(key=lambda l: (l["readings"][0][1][0], l["readings"][0][1][1]))
        prev = None
        for l in lessons:
            reads, mp3 = l["readings"], l["page"]["mp3s"][0]
            # Prefer a reading that starts where the lesson before ended; among
            # those, the one most sources agree on; then label, heading, title, address.
            choice = max(reads, key=lambda rd: (site_follows(prev, rd[1]), agreement(rd, reads, mp3),
                                                -reads.index(rd)))
            if l["label"] and reads[0][0] == "label" and reads[0][1] != choice[1]:
                warn(f"{display}: site label '{l['label']}' looks like a typo; used the page's "
                     f"{choice[0]} ({fmt_title(display, choice[1])}) ({l['href']})")
            elif choice[0] == "label" and len(reads) > 1 and all(rd[1] != choice[1] for rd in reads[1:]):
                warn(f"{display}: link label '{l['label']}' doesn't match its page, which says "
                     f"{fmt_title(display, reads[1][1])}; used the label ({l['href']})")
            l["site"] = choice[1]
            prev = choice[1]
        # Pages found only in the sitemap fill gaps; ones that repeat pesukim a
        # linked lesson already covers are old copies and are left out.
        # Where two pages start at the same pasuk, the longer one goes first.
        for l in sorted(extras, key=lambda l: (l["readings"][0][1][0], l["readings"][0][1][1],
                                               -l["readings"][0][1][2], -l["readings"][0][1][3])):
            taken = [x["site"] for x in lessons]
            r = next((trim(rd[1], taken, counts) for rd in l["readings"]
                      if fits(rd[1], counts) and trim(rd[1], taken, counts)), None)
            if r is None:
                print(f"  {display}: sitemap page {l['href']} repeats pesukim already covered; left out", flush=True)
                continue
            full = l["readings"][0][1]
            l["site"] = r
            lessons.append(l)
            warn(f"{display}: added {fmt_title(display, r)}, which the sefer page doesn't link to"
                 + (f" (its audio covers {fmt_title(display, full)})" if r != full else "")
                 + f" ({l['href']})")
        lessons.sort(key=lambda l: (l["site"][0], l["site"][1]))

        # 2. Translate the site's numbering into Sefaria's, where they differ.
        to_sefaria = numbering_map(display, lessons, counts)

        # 3. Check the lessons follow on from each other in Sefaria's numbering.
        settled, prev = [], None
        for l in lessons:
            r = to_sefaria(l["site"])
            if r is None or not fits(r, counts):
                warn(f"{display}: {fmt_title(display, l['site'])} isn't in Sefaria's text; skipped ({l['href']})")
                continue
            if r != l["site"]:
                l["note"] = f"site {fmt_title(display, l['site'])}"
            exp = next_start(prev, counts) if prev else (1, 1)
            if starts_after(r, exp):
                warn(f"{display}: no lesson on the site for {fmt_span(exp, r)}; "
                     f"next lesson is {fmt_title(display, r)}")
            elif prev is not None and not starts_after(r, prev[2:]):
                if r == prev:
                    warn(f"{display}: {fmt_title(display, r)} is listed twice; kept the first ({l['href']})")
                    continue
                if (r[2], r[3]) > (prev[2], prev[3]):
                    ns = next_start(prev, counts)
                    warn(f"{display}: {fmt_title(display, r)} overlaps the lesson before it; "
                         f"listed as {fmt_title(display, ns + r[2:])} ({l['href']})")
                    r = ns + r[2:]
                else:
                    warn(f"{display}: {fmt_title(display, r)} is inside the lesson before it; left out ({l['href']})")
                    continue
            settled.append((r, l))
            prev = r
        mid_intros.sort(key=lambda x: x[0])
        for r, l in settled + [(None, None)]:
            while mid_intros and (r is None or mid_intros[0][0] <= r[0]):
                c, href, page = mid_intros.pop(0)
                add({"id": f"{slug}-{c}-intro", "sefer": display,
                     "title": f"Introduction to {display} {c}", "sefariaRef": "",
                     "mp3Url": clean_mp3(page["mp3s"][0])})
            if r is None:
                break
            add({"id": fmt_id(slug, r), "sefer": display, "title": fmt_title(display, r),
                 "sefariaRef": fmt_ref(sefaria_name, r), "mp3Url": clean_mp3(l["page"]["mp3s"][0])})
        if counts and prev and (prev[2], prev[3]) != (len(counts), counts[-1]):
            warn(f"{display}: last lesson ends at {prev[2]}:{prev[3]}, the sefer ends at {len(counts)}:{counts[-1]}")
            unfinished.append(display)

    # A linked lesson page that wouldn't load would leave a hole, so don't save.
    # Pages only the sitemap lists are often not lessons; a few may fail.
    bad = sorted(unreadable & on_sefer_pages)
    other = sorted(unreadable - on_sefer_pages)
    for key in other:
        warn(f"{key} (listed only in the sitemap) wouldn't load; left out this time")
    if bad or len(other) > 3:
        stop(f"{len(bad or other)} lesson pages wouldn't load (for example {(bad or other)[0]}), "
             "so lessons would be missing. Run it again later.")

    # Where the program is up to: the newest lesson of the first sefer the site
    # is still recording, or, between sefarim, the last lesson before the first
    # sefer it hasn't started. The app counts how far each learner is from it.
    place_sefer = unfinished[0] if unfinished else None
    if not place_sefer:
        recorded = {c["sefer"] for c in catalog if c["sefariaRef"]}
        has = [slug for slug, display, *_ in BOOKS if display in recorded]
        missing = [slug for slug, *_ in BOOKS if slug not in has]
        before = [slug for slug in has if missing and BOOK_ORDER[slug] < BOOK_ORDER[missing[0]]]
        if before:
            place_sefer = book_info[max(before, key=BOOK_ORDER.get)][1]
    place = [c for c in catalog if c["sefer"] == place_sefer and c["sefariaRef"]]
    if place:
        place[-1]["latest"] = True
        print(f"The program is up to {place[-1]['title']}")

    lessons_only = [c for c in catalog if c["sefariaRef"]]
    print(f"\n{len(catalog)} entries ({len(lessons_only)} lessons, {len(catalog) - len(lessons_only)} introductions)")

    # Safety net: never replace a good catalog with a broken one.
    if len(lessons_only) < 100:
        stop(f"only {len(lessons_only)} lessons found.")
    old_lessons = [p for p in previous if isinstance(p, dict) and p.get("sefariaRef")]
    if old_lessons and len(lessons_only) < 0.9 * len(old_lessons):
        stop(f"the lesson count fell from {len(old_lessons)} to {len(lessons_only)}.")
    old_all = [p for p in previous if isinstance(p, dict)]
    if old_all and len(catalog) < 0.9 * len(old_all):
        stop(f"the number of entries fell from {len(old_all)} to {len(catalog)}.")
    before, after = {}, {}
    for items, tally in ((old_all, before), (catalog, after)):  # introductions count too
        for e in items:
            tally[e.get("sefer")] = tally.get(e.get("sefer"), 0) + 1
    shrunk = [f"{k} ({n} to {after.get(k, 0)})" for k, n in before.items()
              if n - after.get(k, 0) > max(3, n // 10)]
    if shrunk:
        stop("these sefarim lost lessons since the last run: " + ", ".join(shrunk) + ".")

    if not HTML_CACHE:
        save_pages()  # keep this run's reading even if the checks below fail
    problems = spot_check(catalog)
    for p in problems:
        warn(p)
    if len(problems) > 3:
        stop(f"{len(problems)} lessons failed the spot check.")

    # From here on the run finishes even if it is asked to stop.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    write_json(PAGES_FILE, dict(sorted(pages_now.items())), 0)  # only pages still in use
    write_json(CATALOG_FILE, catalog, 1)
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write(f"{len(lessons_only)} lessons and {len(catalog) - len(lessons_only)} introductions.\n")
        f.write(f"{len(warnings)} notes:\n" + "\n".join(warnings) + "\n")
    print(f"Saved {CATALOG_FILE}; {len(warnings)} notes in {REPORT_FILE}")


def on_signal(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, on_signal)
    try:
        main()
    except (Exception, KeyboardInterrupt) as e:  # stop() itself exits through SystemExit
        stop(f"the run was cut short ({type(e).__name__}: {e}). Run it again later.")
