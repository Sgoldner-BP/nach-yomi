import json
import re
from urllib.parse import unquote

# Canonical mapping of Sefer names/aliases -> (Display Sefer, Sefaria Book Name)
BOOK_ALIASES = {
    "yehoshua": ("Yehoshua", "Joshua"),
    "joshua": ("Yehoshua", "Joshua"),
    "shoftim": ("Shoftim", "Judges"),
    "judges": ("Shoftim", "Judges"),
    "shmuel 1": ("Shmuel I", "I Samuel"),
    "shmuel i": ("Shmuel I", "I Samuel"),
    "1 samuel": ("Shmuel I", "I Samuel"),
    "i samuel": ("Shmuel I", "I Samuel"),
    "shmuel 2": ("Shmuel II", "II Samuel"),
    "shmuel ii": ("Shmuel II", "II Samuel"),
    "2 samuel": ("Shmuel II", "II Samuel"),
    "ii samuel": ("Shmuel II", "II Samuel"),
    "melachim 1": ("Melachim I", "I Kings"),
    "melachim i": ("Melachim I", "I Kings"),
    "1 kings": ("Melachim I", "I Kings"),
    "i kings": ("Melachim I", "I Kings"),
    "melachim 2": ("Melachim II", "II Kings"),
    "melachim ii": ("Melachim II", "II Kings"),
    "2 kings": ("Melachim II", "II Kings"),
    "ii kings": ("Melachim II", "II Kings"),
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
    "rus": ("Rus", "Ruth"),
    "ruth": ("Rus", "Ruth"),
    "eicha": ("Eicha", "Lamentations"),
    "lamentations": ("Eicha", "Lamentations"),
    "koheles": ("Koheles", "Ecclesiastes"),
    "kohelet": ("Koheles", "Ecclesiastes"),
    "esther": ("Esther", "Esther"),
    "daniel": ("Daniel", "Daniel"),
    "ezra": ("Ezra", "Ezra"),
    "nechemia": ("Nechemia", "Nehemiah"),
    "nehemiah": ("Nechemia", "Nehemiah"),
    "divrei hayamim 1": ("Divrei HaYamim I", "I Chronicles"),
    "divrei 1": ("Divrei HaYamim I", "I Chronicles"),
    "1 chronicles": ("Divrei HaYamim I", "I Chronicles"),
    "divrei hayamim 2": ("Divrei HaYamim II", "II Chronicles"),
    "divrei 2": ("Divrei HaYamim II", "II Chronicles"),
    "2 chronicles": ("Divrei HaYamim II", "II Chronicles"),
}

SORTED_ALIASES = sorted(BOOK_ALIASES.keys(), key=len, reverse=True)


def resolve_book(text):
    """Find matching Sefer and Sefaria book name from arbitrary text."""
    if not text:
        return None, None
    norm = re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()
    norm = re.sub(r"\s+", " ", norm)
    for alias in SORTED_ALIASES:
        if re.search(rf"(?:^|\b){re.escape(alias)}(?:\b|$)", norm):
            return BOOK_ALIASES[alias]
    return None, None


def extract_ref(sefaria_book, *sources):
    """Extract a valid Sefaria reference from filenames, titles, or URLs."""
    if not sefaria_book:
        return ""
    for src in sources:
        if not src:
            continue
        cleaned = unquote(str(src))
        # Strip WordPress upload date path like /wp-content/uploads/2025/01/
        cleaned = re.sub(r"https?://[^\s]+?/uploads/(?:\d{4}/\d{2}/)?", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\.mp3$", "", cleaned, flags=re.I)
        # Avoid confusing book numbers like "1 Samuel" or "Melachim 2" with chapter numbers
        cleaned = re.sub(
            r"\b(?:shmuel|samuel|melachim|kings|divrei(?:\s+hayamim)?)\s*(?:1|2|i|ii)\b",
            " ",
            cleaned,
            flags=re.I,
        )

        # Match chapter:verse or chapter:verse-verse
        m = re.search(r"\b(\d{1,3})\s*[:.]\s*(\d{1,3})(?:\s*[-–—]\s*(\d{1,3}))?\b", cleaned)
        if m:
            ch, v1, v2 = map(int, m.groups())
            if 1 <= ch <= 150 and 1 <= v1 <= 176:
                return f"{sefaria_book} {ch}:{v1}-{v2}" if v2 else f"{sefaria_book} {ch}:{v1}"

        # Match hyphen/underscore separated numbers like 1-1-9 or 01_01_09
        m = re.search(r"(?:^|[^\d])(\d{1,3})[-_](\d{1,3})(?:[-_](\d{1,3}))?(?:[^\d]|$)", cleaned)
        if m:
            ch, v1, v2 = map(int, m.groups())
            if 1 <= ch <= 150 and 1 <= v1 <= 176:
                return f"{sefaria_book} {ch}:{v1}-{v2}" if v2 else f"{sefaria_book} {ch}:{v1}"

    return ""


def format_title(sefer, sefaria_ref, mp3_url, existing_title):
    """Produce a human-readable lesson title."""
    fname = unquote((mp3_url or "").rstrip("/").split("/")[-1])
    stem = re.sub(r"\.mp3$", "", fname, flags=re.I)

    if "intro" in stem.lower() and "nach" in stem.lower():
        return "Nach Yomi Introduction"

    if sefaria_ref and " " in sefaria_ref:
        ref_part = sefaria_ref.rsplit(" ", 1)[1].replace("-", "–")
        return f"{sefer} {ref_part}"

    if existing_title and not existing_title.lower().startswith("http") and ".mp3" not in existing_title.lower():
        return existing_title.strip()

    pretty = re.sub(r"[-_]+", " ", stem).strip()
    return pretty.title() if pretty else sefer


def main():
    with open("nach_catalog.json", "r", encoding="utf-8") as f:
        items = json.load(f)

    updated = []
    for idx, item in enumerate(items, start=1):
        mp3_url = item.get("mp3Url", "")
        old_sefer = item.get("sefer", "")
        old_title = item.get("title", "")
        old_ref = item.get("sefariaRef", "")

        sefer, sefaria_book = resolve_book(old_sefer)
        if not sefer:
            sefer, sefaria_book = resolve_book(old_title)
        if not sefer:
            sefer, sefaria_book = resolve_book(mp3_url)
        sefer = sefer or (old_sefer.replace("Sefer ", "").strip() if old_sefer else "Nach")

        ref = extract_ref(sefaria_book, old_ref, old_title, mp3_url) or old_ref
        title = format_title(sefer, ref, mp3_url, old_title)

        updated.append({
            "id": item.get("id") or f"lesson-{idx}",
            "sefer": sefer,
            "title": title,
            "sefariaRef": ref,
            "mp3Url": mp3_url,
        })

    with open("nach_catalog.json", "w", encoding="utf-8") as f:
        json.dump(updated, f, indent=2, ensure_ascii=False)

    print(f"Formatted {len(updated)} lessons in nach_catalog.json.")


if __name__ == "__main__":
    main()
