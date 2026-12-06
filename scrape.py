import json
import re
import time
from urllib.parse import urljoin, unquote
import requests
from bs4 import BeautifulSoup

INDEX_URL = "https://2mishnasaday.com/nach-index/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}

# Maps lowercase keywords -> (Display Sefer Name, Sefaria Book Name)
BOOK_MAP = {
    "yehoshua": ("Yehoshua", "Joshua"),
    "joshua": ("Yehoshua", "Joshua"),
    "shoftim": ("Shoftim", "Judges"),
    "judges": ("Shoftim", "Judges"),
    "shmuel 1": ("Shmuel I", "I Samuel"),
    "shmuel-1": ("Shmuel I", "I Samuel"),
    "shmuel1": ("Shmuel I", "I Samuel"),
    "shmuel i": ("Shmuel I", "I Samuel"),
    "shmuel-i": ("Shmuel I", "I Samuel"),
    "1 samuel": ("Shmuel I", "I Samuel"),
    "shmuel 2": ("Shmuel II", "II Samuel"),
    "shmuel-2": ("Shmuel II", "II Samuel"),
    "shmuel2": ("Shmuel II", "II Samuel"),
    "shmuel ii": ("Shmuel II", "II Samuel"),
    "shmuel-ii": ("Shmuel II", "II Samuel"),
    "2 samuel": ("Shmuel II", "II Samuel"),
    "melachim 1": ("Melachim I", "I Kings"),
    "melachim-1": ("Melachim I", "I Kings"),
    "melachim1": ("Melachim I", "I Kings"),
    "melachim i": ("Melachim I", "I Kings"),
    "melachim 2": ("Melachim II", "II Kings"),
    "melachim-2": ("Melachim II", "II Kings"),
    "melachim2": ("Melachim II", "II Kings"),
    "melachim ii": ("Melachim II", "II Kings"),
    "yeshayahu": ("Yeshaya", "Isaiah"),
    "yeshaya": ("Yeshaya", "Isaiah"),
    "isaiah": ("Yeshaya", "Isaiah"),
    "yirmiyahu": ("Yirmiya", "Jeremiah"),
    "yirmiya": ("Yirmiya", "Jeremiah"),
    "jeremiah": ("Yirmiya", "Jeremiah"),
    "yechezkel": ("Yechezkel", "Ezekiel"),
    "yehezkel": ("Yechezkel", "Ezekiel"),
    "ezekiel": ("Yechezkel", "Ezekiel"),
    "hoshea": ("Hoshea", "Hosea"),
    "hosea": ("Hoshea", "Hosea"),
    "yoel": ("Yoel", "Joel"),
    "joel": ("Yoel", "Joel"),
    "amos": ("Amos", "Amos"),
    "ovadia": ("Ovadia", "Obadiah"),
    "ovadiah": ("Ovadia", "Obadiah"),
    "yonah": ("Yona", "Jonah"),
    "yona": ("Yona", "Jonah"),
    "jonah": ("Yona", "Jonah"),
    "micha": ("Micha", "Micah"),
    "micah": ("Micha", "Micah"),
    "nachum": ("Nachum", "Nahum"),
    "nahum": ("Nachum", "Nahum"),
    "chavakuk": ("Chavakuk", "Habakkuk"),
    "habakkuk": ("Chavakuk", "Habakkuk"),
    "tzefania": ("Tzefania", "Zephaniah"),
    "tzefaniah": ("Tzefania", "Zephaniah"),
    "chaggai": ("Chaggai", "Haggai"),
    "chagai": ("Chaggai", "Haggai"),
    "haggai": ("Chaggai", "Haggai"),
    "zechariah": ("Zecharia", "Zechariah"),
    "zecharia": ("Zecharia", "Zechariah"),
    "malachi": ("Malachi", "Malachi"),
    "tehillim": ("Tehillim", "Psalms"),
    "psalms": ("Tehillim", "Psalms"),
    "mishlei": ("Mishlei", "Proverbs"),
    "proverbs": ("Mishlei", "Proverbs"),
    "iyov": ("Iyov", "Job"),
    "shir hashirim": ("Shir HaShirim", "Song of Songs"),
    "shir-hashirim": ("Shir HaShirim", "Song of Songs"),
    "rus": ("Rus", "Ruth"),
    "ruth": ("Rus", "Ruth"),
    "eicha": ("Eicha", "Lamentations"),
    "eichah": ("Eicha", "Lamentations"),
    "koheles": ("Koheles", "Ecclesiastes"),
    "kohelet": ("Koheles", "Ecclesiastes"),
    "esther": ("Esther", "Esther"),
    "daniel": ("Daniel", "Daniel"),
    "ezra": ("Ezra", "Ezra"),
    "nechemia": ("Nechemia", "Nehemiah"),
    "nechemiah": ("Nechemia", "Nehemiah"),
    "divrei hayamim 1": ("Divrei HaYamim I", "I Chronicles"),
    "divrei1": ("Divrei HaYamim I", "I Chronicles"),
    "divrei hayamim 2": ("Divrei HaYamim II", "II Chronicles"),
    "divrei2": ("Divrei HaYamim II", "II Chronicles"),
}

MP3_RE = re.compile(r'https?://[^\s"\'<>\\]+\.mp3', re.IGNORECASE)
SORTED_KEYS = sorted(BOOK_MAP.keys(), key=len, reverse=True)


def get_soup(url):
    r = requests.get(url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.text, BeautifulSoup(r.text, "html.parser")


def detect_book(*texts):
    combined = " ".join(t or "" for t in texts).lower().replace("_", " ")
    combined_norm = re.sub(r"\s+", " ", combined)
    for k in SORTED_KEYS:
        if k in combined_norm:
            return BOOK_MAP[k]
    return None, None


def extract_sefaria_ref(sefaria_book, *texts):
    if not sefaria_book:
        return ""

    for raw in texts:
        if not raw:
            continue
        t = unquote(raw)
        # Strip out URL path & year folders like /2024/05/
        t = re.sub(r"https?://[^/]+/.*?/uploads/(?:\d{4}/\d{2}/)?", "", t, flags=re.I)
        t = re.sub(r"\.mp3$", "", t, flags=re.I)
        # Remove leading book number like "Shmuel 1" or "Melachim 2" so it isn't mistaken for chapter
        t_clean = re.sub(
            r"(?:shmuel|melachim|samuel|kings|divrei\s*hayamim)\s*[-_]?\s*[12]\b",
            "",
            t,
            flags=re.I,
        )

        # 1. Cross-chapter range: e.g. 1:10-2:5
        m = re.search(r"(\d{1,3})\s*:\s*(\d{1,3})\s*[-–]\s*(\d{1,3})\s*:\s*(\d{1,3})", t_clean)
        if m:
            c1, v1, c2, v2 = map(int, m.groups())
            if 1 <= c1 <= 150 and 1 <= v1 <= 176 and 1 <= c2 <= 150 and 1 <= v2 <= 176:
                return f"{sefaria_book} {c1}:{v1}-{c2}:{v2}"

        # 2. Standard chapter:verse(-verse): e.g. 1:1-9 or 1:1–9
        m = re.search(r"(\d{1,3})\s*:\s*(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?", t_clean)
        if m:
            ch, v1, v2 = m.groups()
            if 1 <= int(ch) <= 150 and 1 <= int(v1) <= 176:
                return f"{sefaria_book} {int(ch)}:{int(v1)}-{int(v2)}" if v2 else f"{sefaria_book} {int(ch)}:{int(v1)}"

        # 3. "Perek 1 Pasuk 1-9" or "Ch 1 v 1-9"
        m = re.search(
            r"(?:perek|chapter|ch\.?)\s*(\d{1,3})\D{1,15}(?:pasuk|pesukim|verse|v\.?)\s*(\d{1,3})(?:\s*(?:-|–|to)\s*(\d{1,3}))?",
            t_clean,
            flags=re.I,
        )
        if m:
            ch, v1, v2 = m.groups()
            if 1 <= int(ch) <= 150 and 1 <= int(v1) <= 176:
                return f"{sefaria_book} {int(ch)}:{int(v1)}-{int(v2)}" if v2 else f"{sefaria_book} {int(ch)}:{int(v1)}"

        # 4. Filename separators: e.g. Yehoshua-1-1-9 or Yehoshua_01_01_09 or 1-1-9
        m = re.search(r"(?<!\d)(\d{1,3})[-_](\d{1,3})(?:[-_](\d{1,3}))?(?!\d)", t_clean)
        if m:
            ch, v1, v2 = m.groups()
            if 1 <= int(ch) <= 150 and 1 <= int(v1) <= 176:
                return f"{sefaria_book} {int(ch)}:{int(v1)}-{int(v2)}" if v2 else f"{sefaria_book} {int(ch)}:{int(v1)}"

        # 5. Single chapter fallback: "Perek 1" or "Chapter 1"
        m = re.search(r"(?:perek|chapter|ch\.?)\s*(\d{1,3})\b", t_clean, flags=re.I)
        if m:
            ch = int(m.group(1))
            if 1 <= ch <= 150:
                return f"{sefaria_book} {ch}"

    return ""


def clean_lesson_title(raw_label, mp3_url, sefer, sefaria_ref):
    fname = unquote(mp3_url.rstrip("/").split("/")[-1])
    stem = re.sub(r"\.mp3$", "", fname, flags=re.I)

    if "intro" in stem.lower():
        return "Nach Yomi Introduction"

    # Use anchor/caption text if it's meaningful and not a raw URL
    if raw_label:
        lbl = re.sub(r"\s+", " ", raw_label).strip()
        if lbl and not lbl.lower().startswith("http") and not lbl.lower().endswith(".mp3"):
            if len(lbl) <= 80:
                return lbl

    # Build a clean title from parsed Sefaria numbers if available
    if sefaria_ref:
        nums = sefaria_ref.split(" ")[-1].replace("-", "–")
        return f"{sefer} {nums}"

    # Fallback: prettify the MP3 filename
    pretty = re.sub(r"[-_]+", " ", stem).strip()
    return pretty if pretty else sefer


def find_nearby_label(el):
    # 1. Check figcaption if inside <figure>
    fig = el.find_parent("figure")
    if fig:
        cap = fig.find("figcaption")
        if cap:
            txt = cap.get_text(" ", strip=True)
            if txt:
                return txt

    # 2. Check immediate previous sibling text / heading / paragraph
    node = fig or el
    for sib in node.previous_siblings:
        if getattr(sib, "name", None) in ("p", "h1", "h2", "h3", "h4", "h5", "strong", "b", "div", "span", "li"):
            txt = sib.get_text(" ", strip=True)
            if txt and len(txt) <= 100 and not txt.lower().startswith("http"):
                return txt
        elif isinstance(sib, str):
            txt = sib.strip()
            if txt and len(txt) <= 100 and not txt.lower().startswith("http"):
                return txt
        # Stop scanning if we hit another audio block
        if getattr(sib, "name", None) in ("audio", "figure") or (
            getattr(sib, "find", None) and sib.find("audio")
        ):
            break
    return ""


def extract_all_mp3s(page_html, page_soup, base_url):
    root = page_soup.select_one(".entry-content, article, main") or page_soup
    found = []
    seen = set()

    def add_mp3(url, label=""):
        full_url = urljoin(base_url, url.strip())
        if full_url not in seen:
            seen.add(full_url)
            found.append((full_url, label))

    # Walk DOM in order for <a>, <audio>, <source>
    for el in root.find_all(["a", "audio", "source"]):
        if el.name == "a":
            href = el.get("href", "").strip()
            if ".mp3" in href.lower():
                txt = el.get_text(" ", strip=True)
                if not txt or txt.lower().startswith("http"):
                    txt = find_nearby_label(el)
                add_mp3(href, txt)
        elif el.name == "audio":
            src = el.get("src", "").strip()
            if ".mp3" in src.lower():
                add_mp3(src, find_nearby_label(el))
            for s in el.find_all("source"):
                ssrc = s.get("src", "").strip()
                if ".mp3" in ssrc.lower():
                    add_mp3(ssrc, find_nearby_label(el))
        elif el.name == "source":
            src = el.get("src", "").strip()
            if ".mp3" in src.lower():
                add_mp3(src, find_nearby_label(el))

    # Catch any MP3s in inline JSON/playlists/shortcodes missed by tags
    for m in MP3_RE.findall(page_html):
        add_mp3(m, "")

    return found


def collect_index_links(soup):
    root = soup.select_one(".entry-content, article, main") or soup
    links = []
    seen = set()
    for a in root.find_all("a", href=True):
        href = urljoin(INDEX_URL, a["href"].strip())
        text = a.get_text(" ", strip=True)
        if "2mishnasaday.com" not in href or href in seen:
            continue
        low = href.lower()
        if href == INDEX_URL or any(skip in low for skip in ["mishna-index", "contact", "about", "donate", "subscribe", "pdf"]):
            continue
        seen.add(href)
        links.append((href, text))
    return links


def main():
    print(f"Fetching {INDEX_URL}...")
    _, index_soup = get_soup(INDEX_URL)
    top_links = collect_index_links(index_soup)
    print(f"Found {len(top_links)} links on Nach Index.")

    lessons = []
    seen_mp3s = set()
    seen_ids = {}

    def append_lesson(sefer, title, sefaria_ref, mp3_url):
        if mp3_url in seen_mp3s:
            return
        seen_mp3s.add(mp3_url)

        base_id = re.sub(r"[^a-z0-9]+", "-", f"{sefer}-{title}".lower()).strip("-") or "lesson"
        count = seen_ids.get(base_id, 0) + 1
        seen_ids[base_id] = count
        lesson_id = base_id if count == 1 else f"{base_id}-{count}"

        lessons.append({
            "id": lesson_id,
            "sefer": sefer,
            "title": title,
            "sefariaRef": sefaria_ref,
            "mp3Url": mp3_url,
        })

    for url, link_text in top_links:
        # Direct MP3 on the main index (e.g. Nachintro.mp3)
        if url.lower().endswith(".mp3"):
            sefer, sefaria_book = detect_book(link_text, url)
            if not sefer and "intro" in url.lower():
                sefer = "Introduction"
            sefer = sefer or "Nach"
            ref = extract_sefaria_ref(sefaria_book, link_text, url)
            title = clean_lesson_title(link_text, url, sefer, ref)
            append_lesson(sefer, title, ref, url)
            print(f"[Direct] {sefer} | {title} | {ref or 'no ref'}")
            continue

        # Sefer page: extract EVERY MP3 on the page
        try:
            page_html, page_soup = get_soup(url)
        except Exception as e:
            print(f"Skip {url}: {e}")
            continue

        page_sefer, page_sefaria_book = detect_book(link_text, url)
        mp3_entries = extract_all_mp3s(page_html, page_soup, url)

        if mp3_entries:
            print(f"[{page_sefer or link_text}] Found {len(mp3_entries)} MP3s on {url}")
            for mp3_url, raw_label in mp3_entries:
                sefer, sefaria_book = detect_book(raw_label, mp3_url)
                sefer = sefer or page_sefer or re.sub(r"^(?:sefer|megillat|megillas)\s+", "", link_text, flags=re.I).strip() or "Nach"
                sefaria_book = sefaria_book or page_sefaria_book
                ref = extract_sefaria_ref(sefaria_book, raw_label, mp3_url)
                title = clean_lesson_title(raw_label, mp3_url, sefer, ref)
                append_lesson(sefer, title, ref, mp3_url)

        time.sleep(0.2)

    with open("nach_catalog.json", "w", encoding="utf-8") as f:
        json.dump(lessons, f, indent=2, ensure_ascii=False)

    print(f"\nDone! Saved {len(lessons)} total lessons to nach_catalog.json")


if __name__ == "__main__":
    main()
