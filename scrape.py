import json
import re
import time
from urllib.parse import urljoin, unquote
import requests
from bs4 import BeautifulSoup

INDEX_URL = "https://2mishnasaday.com/nach-index/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}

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
    "1 kings": ("Melachim I", "I Kings"),
    "melachim 2": ("Melachim II", "II Kings"),
    "melachim-2": ("Melachim II", "II Kings"),
    "melachim2": ("Melachim II", "II Kings"),
    "melachim ii": ("Melachim II", "II Kings"),
    "2 kings": ("Melachim II", "II Kings"),
    "yeshaya": ("Yeshaya", "Isaiah"),
    "yeshayahu": ("Yeshaya", "Isaiah"),
    "isaiah": ("Yeshaya", "Isaiah"),
    "yirmiya": ("Yirmiya", "Jeremiah"),
    "yirmiyahu": ("Yirmiya", "Jeremiah"),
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
    "obadiah": ("Ovadia", "Obadiah"),
    "yona": ("Yona", "Jonah"),
    "yonah": ("Yona", "Jonah"),
    "jonah": ("Yona", "Jonah"),
    "micha": ("Micha", "Micah"),
    "micah": ("Micha", "Micah"),
    "nachum": ("Nachum", "Nahum"),
    "nahum": ("Nachum", "Nahum"),
    "chavakuk": ("Chavakuk", "Habakkuk"),
    "habakkuk": ("Chavakuk", "Habakkuk"),
    "tzefania": ("Tzefania", "Zephaniah"),
    "zephaniah": ("Tzefania", "Zephaniah"),
    "chagai": ("Chagai", "Haggai"),
    "haggai": ("Chagai", "Haggai"),
    "zecharia": ("Zecharia", "Zechariah"),
    "zechariah": ("Zecharia", "Zechariah"),
    "malachi": ("Malachi", "Malachi"),
    "tehillim": ("Tehillim", "Psalms"),
    "psalms": ("Tehillim", "Psalms"),
    "mishlei": ("Mishlei", "Proverbs"),
    "proverbs": ("Mishlei", "Proverbs"),
    "iyov": ("Iyov", "Job"),
    "job": ("Iyov", "Job"),
    "shir hashirim": ("Shir HaShirim", "Song of Songs"),
    "shir": ("Shir HaShirim", "Song of Songs"),
    "song of songs": ("Shir HaShirim", "Song of Songs"),
    "rus": ("Rus", "Ruth"),
    "ruth": ("Rus", "Ruth"),
    "eicha": ("Eicha", "Lamentations"),
    "lamentations": ("Eicha", "Lamentations"),
    "koheles": ("Koheles", "Ecclesiastes"),
    "kohelet": ("Koheles", "Ecclesiastes"),
    "ecclesiastes": ("Koheles", "Ecclesiastes"),
    "esther": ("Esther", "Esther"),
    "daniel": ("Daniel", "Daniel"),
    "ezra": ("Ezra", "Ezra"),
    "nechemia": ("Nechemia", "Nehemiah"),
    "nehemiah": ("Nechemia", "Nehemiah"),
    "divrei hayamim 1": ("Divrei HaYamim I", "I Chronicles"),
    "divrei 1": ("Divrei HaYamim I", "I Chronicles"),
    "divrei-1": ("Divrei HaYamim I", "I Chronicles"),
    "1 chronicles": ("Divrei HaYamim I", "I Chronicles"),
    "divrei hayamim 2": ("Divrei HaYamim II", "II Chronicles"),
    "divrei 2": ("Divrei HaYamim II", "II Chronicles"),
    "divrei-2": ("Divrei HaYamim II", "II Chronicles"),
    "2 chronicles": ("Divrei HaYamim II", "II Chronicles"),
}

SORTED_KEYS = sorted(BOOK_MAP.keys(), key=len, reverse=True)
MP3_RE = re.compile(r'https?://[^\s"\'<>]+\.mp3', re.IGNORECASE)


def get_soup(url):
    r = requests.get(url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.text, BeautifulSoup(r.text, "html.parser")


def detect_book(*texts):
    combined = " ".join(t or "" for t in texts).lower()
    combined = re.sub(r"[’'`_-]+", " ", combined)
    combined_norm = re.sub(r"\s+", " ", combined)
    for k in SORTED_KEYS:
        if re.search(rf"(?:^|\b){re.escape(k)}(?:\b|$)", combined_norm):
            return BOOK_MAP[k]
    return None, None


def extract_sefaria_ref(sefaria_book, *texts):
    if not sefaria_book:
        return ""

    for raw in texts:
        if not raw:
            continue
        t = unquote(str(raw))
        t = re.sub(r"https?://[^\s]+?/uploads/(?:\d{4}/\d{2}/)?", "", t, flags=re.I)
        t = re.sub(r"\.mp3$", "", t, flags=re.I)

        # Chapter:verse(-verse)
        m = re.search(r"\b(\d{1,3})\s*[:.]\s*(\d{1,3})(?:\s*[-–—]\s*(\d{1,3}))?\b", t)
        if m:
            ch, v1, v2 = m.groups()
            if 1 <= int(ch) <= 150 and 1 <= int(v1) <= 176:
                return f"{sefaria_book} {ch}:{v1}-{v2}" if v2 else f"{sefaria_book} {ch}:{v1}"

        # Hyphen/underscore separated chapter-verse(-verse)
        m = re.search(r"(?:^|[^\d])(\d{1,3})[-_](\d{1,3})(?:[-_](\d{1,3}))?(?:[^\d]|$)", t)
        if m:
            ch, v1, v2 = m.groups()
            if 1 <= int(ch) <= 150 and 1 <= int(v1) <= 176:
                return f"{sefaria_book} {ch}:{v1}-{v2}" if v2 else f"{sefaria_book} {ch}:{v1}"

        # Single chapter like "Perek 2" or "Chapter 2"
        m = re.search(r"\b(?:perek|chapter|ch\.?)\s*(\d{1,3})\b", t, flags=re.I)
        if m and 1 <= int(m.group(1)) <= 150:
            return f"{sefaria_book} {int(m.group(1))}"

    return ""


def clean_lesson_title(raw_label, mp3_url, sefer, sefaria_ref):
    fname = unquote(mp3_url.rstrip("/").split("/")[-1])
    stem = re.sub(r"\.mp3$", "", fname, flags=re.I)

    if re.search(r"(?:^|[^a-z])nach[-_ ]?intro(?:[^a-z]|$)", stem.lower()):
        return "Nach Yomi Introduction"

    if raw_label:
        lbl = re.sub(r"\s+", " ", str(raw_label)).strip()
        if (
            lbl
            and not lbl.lower().startswith("http")
            and not lbl.lower().endswith(".mp3")
            and lbl.lower() not in {"download", "play", "audio", "listen"}
            and len(lbl) <= 90
        ):
            return lbl

    if sefaria_ref:
        parts = sefaria_ref.rsplit(" ", 1)
        if len(parts) == 2:
            return f"{sefer} {parts[1].replace('-', '–')}"

    pretty = re.sub(r"[-_]+", " ", stem).strip()
    return pretty if pretty else sefer


def find_nearby_label(el):
    fig = el.find_parent("figure")
    if fig:
        cap = fig.find("figcaption")
        if cap:
            txt = cap.get_text(" ", strip=True)
            if txt:
                return txt

    node = fig or el
    for sib in node.previous_siblings:
        if getattr(sib, "name", None) in ("p", "h1", "h2", "h3", "h4", "h5", "strong", "b", "div", "li"):
            txt = sib.get_text(" ", strip=True)
            if txt and len(txt) <= 100 and not txt.lower().startswith("http"):
                return txt
        elif isinstance(sib, str):
            txt = sib.strip()
            if txt and len(txt) <= 100 and not txt.lower().startswith("http"):
                return txt

        if getattr(sib, "name", None) in ("audio", "figure") or (
            getattr(sib, "find", None) and sib.find("audio")
        ):
            break
    return ""


def extract_all_mp3s(page_html, page_soup, base_url):
    entries = []
    seen = set()

    def add_entry(url, label):
        full = urljoin(base_url, url.strip())
        if full.lower().endswith(".mp3") and full not in seen:
            seen.add(full)
            entries.append((full, label or ""))

    for audio in page_soup.find_all("audio"):
        src = audio.get("src")
        if src:
            add_entry(src, find_nearby_label(audio))
        for source in audio.find_all("source", src=True):
            add_entry(source["src"], find_nearby_label(audio))

    for a in page_soup.find_all("a", href=True):
        if ".mp3" in a["href"].lower():
            label = a.get_text(" ", strip=True) or find_nearby_label(a)
            add_entry(a["href"], label)

    for match in MP3_RE.findall(page_html):
        add_entry(match, "")

    return entries


def collect_links(soup):
    root = soup.select_one(".entry-content, article, main") or soup
    links = []
    for a in root.find_all("a", href=True):
        href = urljoin(INDEX_URL, a["href"].strip())
        text = a.get_text(" ", strip=True)
        if "2mishnasaday.com" in href and text:
            links.append((href, text))
    return links


def main():
    _, soup = get_soup(INDEX_URL)
    top_links = collect_links(soup)

    lessons = []
    seen_pages = set()
    seen_mp3s = set()

    def append_lesson(sefer, title, sefaria_ref, mp3_url):
        if mp3_url in seen_mp3s:
            return
        seen_mp3s.add(mp3_url)
        slug = unquote(mp3_url.rstrip("/").split("/")[-1].rsplit(".", 1)[0])
        base_id = re.sub(r"[^a-z0-9]+", "-", f"{sefer}-{slug}".lower()).strip("-") or f"lesson-{len(lessons)+1}"
        lesson_id = base_id
        n = 2
        existing_ids = {x["id"] for x in lessons}
        while lesson_id in existing_ids:
            lesson_id = f"{base_id}-{n}"
            n += 1

        lessons.append({
            "id": lesson_id,
            "sefer": sefer,
            "title": title,
            "sefariaRef": sefaria_ref,
            "mp3Url": mp3_url,
        })

    def process_page(url, link_text, depth=0):
        if url in seen_pages:
            return
        seen_pages.add(url)

        if url.lower().endswith(".mp3"):
            sefer, sefaria_book = detect_book(link_text, url)
            sefer = sefer or "Nach"
            ref = extract_sefaria_ref(sefaria_book, link_text, url)
            title = clean_lesson_title(link_text, url, sefer, ref)
            append_lesson(sefer, title, ref, url)
            return

        try:
            page_html, page_soup = get_soup(url)
        except Exception as e:
            print(f"Skip {url}: {e}")
            return

        page_sefer, page_sefaria_book = detect_book(link_text, url)
        mp3_entries = extract_all_mp3s(page_html, page_soup, url)

        if mp3_entries:
            print(f"[{page_sefer or link_text}] Found {len(mp3_entries)} MP3s on {url}")
            for mp3_url, raw_label in mp3_entries:
                sefer, sefaria_book = detect_book(raw_label, mp3_url)
                sefer = sefer or page_sefer or "Nach"
                sefaria_book = sefaria_book or page_sefaria_book
                ref = extract_sefaria_ref(sefaria_book, raw_label, mp3_url, link_text)
                title = clean_lesson_title(raw_label, mp3_url, sefer, ref)
                append_lesson(sefer, title, ref, mp3_url)
            time.sleep(0.2)
        elif depth == 0:
            for sub_url, sub_title in collect_links(page_soup):
                if sub_url != INDEX_URL and "mishna" not in sub_url.lower():
                    process_page(sub_url, sub_title, depth=1)
                    time.sleep(0.15)

    for url, title in top_links:
        if url == INDEX_URL or any(skip in url.lower() for skip in ["mishna-index", "contact", "about", "donate"]):
            continue
        process_page(url, title, depth=0)
        time.sleep(0.15)

    with open("nach_catalog.json", "w", encoding="utf-8") as f:
        json.dump(lessons, f, indent=2, ensure_ascii=False)

    print(f"\nDone! Saved {len(lessons)} total lessons to nach_catalog.json")


if __name__ == "__main__":
    main()
