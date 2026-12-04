"""citation-forge engine.

Local-first reference list and citation integrity analysis.

Pure standard library: no API keys, no network calls, no LLM.
The engine parses a brief, extracts a reference list and (optionally) the
in-text citations, runs the rule set, scores the list on five axes and
re-renders the bibliography in the selected style.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field, asdict

# --------------------------------------------------------------- constants

STYLE_ALIASES = {
    "apa": "apa7", "apa7": "apa7", "apa 7": "apa7",
    "mla": "mla9", "mla9": "mla9", "mla 9": "mla9",
    "chicago": "chicago17", "chicago17": "chicago17", "chicago 17": "chicago17",
    "ieee": "ieee",
    "harvard": "harvard",
}

STYLE_LABELS = {
    "apa7": "APA 7th edition",
    "mla9": "MLA 9th edition",
    "chicago17": "Chicago 17th (author-date)",
    "ieee": "IEEE",
    "harvard": "Harvard",
}

STYLES = ["apa7", "mla9", "chicago17", "ieee", "harvard"]
NUMERIC_STYLES = {"ieee"}
QUOTED_TITLE_STYLES = {"mla9", "chicago17", "ieee"}

AXIS_DEFS = [
    ("structure", "Structure and consistency", "Is every entry a well formed, complete reference?"),
    ("style", "Style compliance", "Does the list follow the rules of the chosen style?"),
    ("integrity", "Citation integrity", "Do the in-text citations and the reference list agree?"),
    ("quality", "Source quality", "Are the sources findable, current and scholarly?"),
    ("completeness", "Completeness", "Does the list carry everything a reader needs?"),
]

PROFILES = {
    "general": {
        "label": "General reference list",
        "weights": {"structure": 20, "style": 25, "integrity": 25, "quality": 15, "completeness": 15},
    },
    "student_essay": {
        "label": "Student essay",
        "weights": {"structure": 15, "style": 30, "integrity": 30, "quality": 10, "completeness": 15},
    },
    "journal_submission": {
        "label": "Journal submission",
        "weights": {"structure": 20, "style": 30, "integrity": 25, "quality": 15, "completeness": 10},
    },
    "literature_review": {
        "label": "Literature review",
        "weights": {"structure": 15, "style": 15, "integrity": 20, "quality": 35, "completeness": 15},
    },
    "humanities": {
        "label": "Humanities / MLA",
        "weights": {"structure": 20, "style": 35, "integrity": 25, "quality": 5, "completeness": 15},
    },
}

DOC_TYPES = {
    "research_paper": {
        "label": "Research paper",
        "expected_refs": 10,
        "needs_doi": True,
        "freshness_years": 10,
        "scholarly_expected": True,
    },
    "essay": {
        "label": "Course essay",
        "expected_refs": 6,
        "needs_doi": False,
        "freshness_years": 15,
        "scholarly_expected": False,
    },
    "literature_review": {
        "label": "Literature review",
        "expected_refs": 20,
        "needs_doi": True,
        "freshness_years": 10,
        "scholarly_expected": True,
    },
    "thesis": {
        "label": "Thesis / dissertation",
        "expected_refs": 25,
        "needs_doi": False,
        "freshness_years": 15,
        "scholarly_expected": True,
    },
    "report": {
        "label": "Report / white paper",
        "expected_refs": 8,
        "needs_doi": False,
        "freshness_years": 8,
        "scholarly_expected": False,
    },
    "web_article": {
        "label": "Web article / blog post",
        "expected_refs": 4,
        "needs_doi": False,
        "freshness_years": 5,
        "scholarly_expected": False,
    },
}

SEVERITY_PENALTY = {"critical": 28.0, "high": 16.0, "medium": 8.0, "low": 3.0}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

VERDICT_BANDS = [
    (90, "citation_ready", "Citation ready"),
    (75, "minor_fixes", "Minor fixes needed"),
    (60, "needs_attention", "Needs attention"),
    (40, "needs_work", "Needs work"),
    (0, "not_ready", "Not citation ready"),
]

MONTHS = {
    "january": "Jan", "february": "Feb", "march": "Mar", "april": "Apr",
    "may": "May", "june": "Jun", "july": "Jul", "august": "Aug",
    "september": "Sep", "october": "Oct", "november": "Nov", "december": "Dec",
}
MONTH_NAMES = set(MONTHS) | {"jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}

ABBREV_WORDS = {
    "dr", "mr", "mrs", "ms", "prof", "st", "jr", "sr", "vs", "etc",
    "inc", "ltd", "co", "vol", "no", "pp", "ed", "eds", "al",
    "press", "univ", "dept", "assn", "bros",
}

STOP_BEFORE_NARRATIVE = {
    "see", "and", "or", "but", "e", "g", "i", "cf", "also", "however",
    "therefore", "thus", "in", "the", "a", "an", "of", "to", "for", "with",
}


def DOLLAR(v):
    return chr(36) + ("%0.2f" % v)


# --------------------------------------------------------------- utilities

def norm(text):
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", str(text))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def clean_doi(text):
    return (text or "").strip().rstrip(".,;:)\"'").lower()


def split_sentences(text):
    """Split on sentence periods without breaking abbreviations or initials."""
    parts = []
    buf = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        buf += ch
        if ch == ".":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == " " or i + 1 == n:
                token = re.split(r"[\s(\[]", buf)[-1].strip()
                bare = token.rstrip(".").lower()
                is_abbrev = (
                    bare in ABBREV_WORDS
                    or bare in MONTH_NAMES
                    or (re.fullmatch(r"([A-Za-z]\.)+", token.rstrip(".")) is not None)
                    or (len(bare) == 1 and bare.isalpha())
                )
                if not is_abbrev:
                    parts.append(buf.strip())
                    buf = ""
        i += 1
    if buf.strip():
        parts.append(buf.strip())
    return parts


def first_sentence(text):
    sents = split_sentences(text or "")
    return sents[0].rstrip(".") if sents else ""


def strip_doi_url(text):
    t = re.sub(r"https?://\S+", " ", text or "")
    t = re.sub(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?10\.\d{4,9}/\S+", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def parse_year(text):
    body = strip_doi_url(text or "")
    m = re.search(r"\(((?:19|20)\d{2})([a-z])?\)", body)
    if m:
        return m.group(1) + (m.group(2) or ""), m.group(0)
    m = re.search(r"\b((?:19|20)\d{2})([a-z])?\b", body)
    if m:
        return m.group(1) + (m.group(2) or ""), m.group(0)
    return "", ""


def parse_month(text):
    body = strip_doi_url(text or "")
    for name in sorted(MONTH_NAMES, key=len, reverse=True):
        m = re.search(r"\b" + re.escape(name) + r"\b", body, re.I)
        if m:
            return m.group(0).lower()
    return ""


def find_doi(text):
    body = text or ""
    m = re.search(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[^\s\"'<>]+)", body, re.I)
    if not m:
        return "", False, False
    doi = clean_doi(m.group(1))
    return doi, bool(re.search(r"https?://(?:dx\.)?doi\.org/", body, re.I)), bool(re.search(r"\bdoi:\s*10\.", body, re.I))


def find_url(text):
    m = re.search(r"https?://[^\s\"'<>]+", text or "")
    if not m:
        return ""
    return m.group(0).rstrip(".,;)")



# --------------------------------------------------------------- data model

@dataclass
class Reference:
    raw: str = ""
    index: int = 0
    numeric_prefix: bool = False
    author_raw: str = ""
    authors: list = field(default_factory=list)
    year: str = ""
    month: str = ""
    title: str = ""
    container: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    publisher: str = ""
    edition: str = ""
    doi: str = ""
    url: str = ""
    is_proceedings: bool = False
    doi_as_url: bool = False
    doi_prefixed: bool = False
    type: str = "unknown"
    sort_key: str = ""
    problems: list = field(default_factory=list)


@dataclass
class InText:
    raw: str = ""
    surnames: list = field(default_factory=list)
    year: str = ""
    page: str = ""
    number: int = 0
    kind: str = "parenthetical"


# --------------------------------------------------------------- parsing

NUM_PREFIX = re.compile(r"^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)])\s+")


def parse_author_date_authors(text):
    if not text:
        return []
    text = text.strip().strip(",")
    out = []
    for m in re.finditer(
        r"([A-Za-z'’\-]+(?:\s+[A-Za-z'’\-]+)?),\s*((?:[A-Z]\.(?:\s*[A-Z]\.)*)|[A-Z]\.)", text
    ):
        out.append({
            "surname": m.group(1).strip(),
            "given": re.sub(r"\s+", " ", m.group(2)).strip(),
            "literal": m.group(0).strip(),
        })
    if out:
        return out
    for chunk in re.split(r"\s*&\s*|\s+and\s+|,\s*", text):
        chunk = chunk.strip(" .")
        if not chunk:
            continue
        words = chunk.split()
        out.append({
            "surname": words[-1],
            "given": " ".join(words[:-1]),
            "literal": chunk,
        })
    return out


def parse_mla_authors(text):
    if not text:
        return []
    text = text.strip().strip(",.")
    out = []
    rest = text
    m = re.match(r"^([A-Za-z'’\-]+),\s*([^,]+?)(?=,|\s+and\s+|$)", text)
    if m:
        out.append({
            "surname": m.group(1),
            "given": m.group(2).strip(),
            "literal": m.group(0).strip(),
        })
        rest = text[m.end():]
    else:
        rest = text
    rest = re.sub(r"^,?\s*and\s+|,\s*and\s+", "", rest, flags=re.I)
    for chunk in re.split(r",\s*and\s+|\s+and\s+|,\s*", rest):
        chunk = chunk.strip(" .")
        if not chunk:
            continue
        words = chunk.split()
        if len(words) >= 2:
            out.append({"surname": words[-1], "given": " ".join(words[:-1]), "literal": chunk})
        else:
            out.append({"surname": chunk, "given": "", "literal": chunk})
    return out


def parse_initials_authors(text):
    if not text:
        return []
    out = []
    text = text.strip().strip(",.")
    chunks = re.split(r",\s*and\s+|\s+and\s+|(?<=[A-Z]\.),\s*", text)
    for chunk in chunks:
        chunk = chunk.strip(" .")
        if not chunk:
            continue
        m = re.match(r"^((?:[A-Z]\.\s*)+)([A-Za-z'’\-]+(?: [A-Za-z'’\-]+)?)$", chunk)
        if m:
            out.append({
                "surname": m.group(2).strip(),
                "given": re.sub(r"\s+", " ", m.group(1)).strip(),
                "literal": chunk,
                "initials_first": True,
            })
        else:
            words = chunk.split()
            out.append({
                "surname": words[-1] if words else chunk,
                "given": " ".join(words[:-1]),
                "literal": chunk,
            })
    return out


def extract_tail(tail):
    """Pull volume / issue / pages / publisher out of the container tail."""
    out = {"volume": "", "issue": "", "pages": "", "publisher": ""}
    body = strip_doi_url(tail or "")
    body = re.sub(r"\bhttps?\S*", " ", body)

    m = re.search(r"\bvol(?:ume)?\.?\s*(\d+)", body, re.I)
    if m:
        out["volume"] = m.group(1)
    else:
        m = re.search(r",\s*(\d+)\s*(?:\(\s*(?:no\.\s*|issue\s*)?(\d+[A-Za-z]?)\s*\))", body)
        if m:
            out["volume"] = m.group(1)
            if m.group(2):
                out["issue"] = m.group(2)

    if not out["issue"]:
        m = re.search(r"\bno\.\s*(\d+[A-Za-z]?)\b", body, re.I)
        if m:
            out["issue"] = m.group(1)

    if not out["issue"]:
        m = re.search(r"\(\s*(?:no\.\s*|issue\s*)?(\d+[A-Za-z]?)\s*\)", body)
        if m:
            out["issue"] = m.group(1)

    if not out["volume"]:
        m = re.search(r"(?<![A-Za-z0-9])(\d{1,3})\s*\(\s*(?:no\.\s*|issue\s*)?(\d+[A-Za-z]?)\s*\)", body)
        if m and not re.fullmatch(r"(19|20)\d{2}", m.group(1)):
            out["volume"] = m.group(1)
            if not out["issue"]:
                out["issue"] = m.group(2)

    if not out["volume"]:
        m = re.search(r"\b(\d+)\s*,\s*(?:pp?\.\s*)?\d+\s*[-–—]", body)
        if m:
            out["volume"] = m.group(1)

    m = re.search(r"\bpp?\.\s*(\d+\s*[-–—]\s*\d+)", body, re.I)
    if m:
        out["pages"] = re.sub(r"\s+", "", m.group(1))
    else:
        m = re.search(r"(?:^|[,:]\s*)(\d+\s*[-–—]\s*\d+)", body)
        if m:
            out["pages"] = re.sub(r"\s+", "", m.group(1))
        else:
            m = re.search(r"(?:,|\.|;)\s*(\d{1,5})\s*$", body)
            if m:
                out["pages"] = m.group(1)

    if not out["pages"]:
        m = re.search(r"\bpp?\.\s*(\d+)\b", body, re.I)
        if m:
            out["pages"] = m.group(1)

    m = re.search(
        r"(?:^|\.\s*)([A-Z][\w&'’.\- ]{2,40}?(?:Press|Publishing|Publishers|Publisher|House|Books|Routledge|Springer|Wiley|Oxford|Cambridge))",
        body,
    )
    if m:
        out["publisher"] = m.group(1).strip(" ,.")
    return out


CUT_PATTERNS = [
    r",\s*vol\.",
    r",\s*no\.",
    r",\s*pp?\.",
    r",\s*\d+\s*\(",
    r",\s*\d{1,4}\s*,\s*\d",
    r",\s*(?:19|20)\d{2}\b",
    r",\s*https?://",
    r",\s*doi:",
    r"\.\s+https?://",
    r"\.\s+doi:",
    r"\s+\d{1,3}\s*\(\s*\d+[A-Za-z]?\s*\)",
    r":\s*\d+\s*[-–—]",
]


def title_is_quoted(raw, title):
    spans = re.findall(r"[\u201c\"]([^\u201d\"]+)[\u201d\"]", raw or "")
    nt = norm(title)
    if not nt:
        return False
    for span in spans:
        ns = norm(span)
        if ns.startswith(nt) or nt.startswith(ns):
            return True
    return False


def container_from_tail(tail):
    """Cut the container (journal or book title) out of the tail of a reference."""
    t = (tail or "").strip()
    cut = len(t)
    for pat in CUT_PATTERNS:
        m = re.search(pat, t, re.I)
        if m and m.start() < cut:
            cut = m.start()
    return t[:cut].strip(" ,.")


def parse_reference(raw, style="apa7"):
    ref = Reference(raw=(raw or "").strip())
    line = ref.raw
    m = NUM_PREFIX.match(line)
    if m:
        ref.index = int(next(g for g in m.groups() if g))
        ref.numeric_prefix = True
        line = line[m.end():]

    ref.doi, ref.doi_as_url, ref.doi_prefixed = find_doi(line)
    ref.url = find_url(line)
    ref.year, _unused = parse_year(line)
    ref.month = parse_month(line)
    work = re.sub(r"https?://\S+", " ", line)

    if style in ("apa7", "chicago17", "harvard"):
        ym = re.search(r"\(((?:19|20)\d{2}[a-z]?)\)", work)
        if ym:
            ref.author_raw = work[:ym.start()].strip(" ,")
            rest = work[ym.end():].strip(" ,.")
        else:
            ym = re.search(r",\s*((?:19|20)\d{2}[a-z]?)\.?", work)
            if ym:
                ref.author_raw = work[:ym.start()].strip(" ,")
                rest = work[ym.end():].strip(" ,.")
            else:
                bare = re.search(r"^(.{2,140}?)[.,]\s*((?:19|20)\d{2}[a-z]?)\.\s", work)
                if bare:
                    ref.author_raw = bare.group(1).strip(" ,")
                    rest = work[bare.end():].strip(" ,.")
                    ref.year = bare.group(2)
                else:
                    ref.author_raw = ""
                    rest = work
        ref.authors = parse_author_date_authors(ref.author_raw)
        rest = rest.lstrip(". ").strip()
        qm = re.match(r"^[\u201c'\"]([^\u201d'\"]+)[\u201d'\"]\s*,?\s*(.*)$", rest, re.S)
        if qm:
            ref.title = qm.group(1).strip()
            tail = qm.group(2)
        else:
            sents = split_sentences(rest)
            if sents:
                ref.title = sents[0].rstrip(". ")
                tail = " ".join(sents[1:])
            else:
                ref.title = ""
                tail = ""
        ref.title = ref.title.strip('"').strip()
        ref.container = container_from_tail(tail)
        tail_fields = extract_tail(tail)
    elif style == "mla9":
        qm = re.search(r"[\u201c\"]([^\u201d\"]+)[\u201d\"]", work)
        if qm:
            ref.title = qm.group(1).strip().rstrip(".,")
            ref.author_raw = work[:qm.start()].strip(" .,")
            tail = work[qm.end():].strip(" .,")
        else:
            sents = split_sentences(work)
            if len(sents) >= 2:
                ref.author_raw = sents[0].rstrip(".")
                ref.title = sents[1].rstrip(".")
                tail = " ".join(sents[2:])
            else:
                ref.author_raw = ""
                ref.title = sents[0].rstrip(".") if sents else ""
                tail = ""
        ref.authors = parse_mla_authors(ref.author_raw)
        ref.container = container_from_tail(tail)
        tail_fields = extract_tail(tail)
    else:
        qm = re.search(r"[\u201c\"]([^\u201d\"]+)[\u201d\"]", work)
        if qm:
            ref.title = qm.group(1).strip().rstrip(".,")
            ref.author_raw = work[:qm.start()].strip(" ,.")
            tail = work[qm.end():].strip(" ,.")
        else:
            sents = split_sentences(work)
            if len(sents) >= 2:
                ref.author_raw = sents[0].rstrip(" ,")
                ref.title = sents[1].rstrip(".")
                tail = " ".join(sents[2:])
            else:
                ref.author_raw = ""
                ref.title = sents[0].rstrip(".") if sents else ""
                tail = ""
        ref.authors = parse_initials_authors(ref.author_raw)
        ref.container = container_from_tail(tail)
        tail_fields = extract_tail(tail)

    ref.volume = tail_fields["volume"]
    ref.issue = tail_fields["issue"]
    ref.pages = tail_fields["pages"]
    ref.publisher = tail_fields["publisher"]

    em = re.search(r"\b(\d+)(?:st|nd|rd|th)\s+ed", line, re.I)
    if em:
        ref.edition = em.group(1)

    low = line.lower()
    if "thesis" in low or "dissertation" in low:
        ref.type = "thesis"
    elif "working paper" in low or "technical report" in low:
        ref.type = "report"
    elif ref.container and (ref.volume or ref.pages or ref.issue):
        ref.type = "article"
    elif ref.container and ref.publisher:
        ref.type = "chapter"
    elif ref.publisher:
        ref.type = "book"
    elif ref.url:
        ref.type = "web"
    elif ref.container:
        ref.type = "article"
    else:
        ref.type = "unknown"

    ref.is_proceedings = bool(re.search(
        r"\bProc\b|\bConference\b|\bSymposium\b|\bWorkshop\b|\bCongress\b|\bProceedings\b",
        ref.container or "", re.I))

    first = ref.authors[0]["surname"] if ref.authors else ""
    ref.sort_key = norm(first + " " + ref.year + " " + ref.title)
    return ref


def parse_citation_text(text):
    t = text.strip()
    ym = re.search(r"\b((?:19|20)\d{2})([a-z])?\b", t)
    year = (ym.group(1) + (ym.group(2) or "")) if ym else ""
    page = ""
    pm = re.search(r"\bpp?\.\s*(\d{1,4})", t, re.I)
    if pm:
        page = pm.group(1)
    elif not year:
        pm = re.search(r"(\d{1,4})\s*$", t)
        if pm:
            digits = pm.group(1)
            if not (len(digits) == 4 and 1900 <= int(digits) <= 2099):
                page = digits
    if not page and year:
        pm = re.search(r",\s*(\d{1,4})\s*$", t)
        if pm and pm.group(1) != year[:4]:
            page = pm.group(1)
    author_part = t[:ym.start()].rstrip(" ,") if ym else t
    author_part = re.sub(r"\bet\s+al\.?", "", author_part, flags=re.I)
    surnames = []
    for chunk in re.split(r"\s*&\s*|\s+and\s+|,\s*", author_part):
        chunk = chunk.strip()
        if not chunk:
            continue
        word = chunk.split()[0].strip(".")
        if word:
            surnames.append(word)
    if not surnames and not year:
        return None
    return InText(raw=t, surnames=surnames, year=year, page=page)


def parse_intext(block, style="apa7"):
    items = []
    if not block or not block.strip():
        return items
    if style == "ieee":
        for m in re.finditer(r"\[([0-9,\-–\s]+)\]", block):
            for part in m.group(1).split(","):
                part = part.strip()
                if not part:
                    continue
                rng = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
                if rng:
                    for i in range(int(rng.group(1)), int(rng.group(2)) + 1):
                        items.append(InText(raw=m.group(0), number=i, kind="numeric"))
                elif part.isdigit():
                    items.append(InText(raw=m.group(0), number=int(part), kind="numeric"))
        return items

    for m in re.finditer(r"\(([^()]{1,240})\)", block):
        inner = m.group(1).strip()
        before = block[:m.start()].rstrip()
        last_word = ""
        lw = re.search(r"([A-Za-z'’\-]+)$", before)
        if lw:
            last_word = lw.group(1)
        for part in re.split(r";", inner):
            part = part.strip()
            if not part:
                continue
            item = parse_citation_text(part)
            if item is None:
                continue
            if (not item.surnames and item.year) and last_word:
                if last_word.lower() in STOP_BEFORE_NARRATIVE:
                    continue
                if last_word[:1].isupper():
                    continue
            items.append(item)

    for m in re.finditer(r"\b([A-Z][A-Za-z'’\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z'’\-]+)?)\s*\((\d{4}[a-z]?)\)", block):
        items.append(InText(
            raw=m.group(0),
            surnames=[w.strip() for w in re.split(r"\s+and\s+|\s*&\s*", m.group(1))],
            year=m.group(2),
            kind="narrative",
        ))
    return [i for i in items if i.surnames or i.year or i.number]


def parse_brief(text):
    """Split a brief into meta, in-text and reference blocks."""
    blocks = {"meta": [], "in_text": [], "references": []}
    current = "references"
    for raw_line in (text or "").splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        low = stripped.lower()
        if re.match(r"^\[\s*(meta|in[-_ ]?text|references?|bibliography)\s*\]\s*$", low):
            key = stripped.strip("[]").strip().lower()
            if key.startswith("meta"):
                current = "meta"
            elif key.startswith("in"):
                current = "in_text"
            else:
                current = "references"
            continue
        blocks[current].append(line)
    meta = {}
    for line in blocks["meta"]:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        meta[re.sub(r"[^a-z0-9]+", "_", k.strip().lower())] = v.strip()
    refs_text = "\n".join(blocks["references"]).strip()
    intext_text = "\n".join(blocks["in_text"]).strip()
    return meta, intext_text, refs_text


def resolve_style(value):
    v = norm(value or "").strip()
    if not v:
        return "apa7"
    key = re.sub(r"\s+", " ", v.replace("-", " ").replace("_", " "))
    if key in STYLE_ALIASES:
        return STYLE_ALIASES[key]
    for alias, canonical in STYLE_ALIASES.items():
        if key.startswith(alias):
            return canonical
    return "apa7"



# --------------------------------------------------------------- rules

class Findings:
    def __init__(self):
        self.items = []

    def add(self, axis, severity, code, title, why, fix, evidence):
        self.items.append({
            "axis": axis,
            "severity": severity,
            "code": code,
            "title": title,
            "why": why,
            "fix": fix,
            "evidence": evidence,
        })

    def by_axis(self, axis):
        return [f for f in self.items if f["axis"] == axis]

    def penalty(self, axis):
        total = 0.0
        for f in self.by_axis(axis):
            total += SEVERITY_PENALTY.get(f["severity"], 0.0)
        return total


def check_structure(refs, style, f):
    for ref in refs:
        if len(ref.raw.strip()) < 12:
            f.add("structure", "high", "S01", "Entry is too short to be a reference",
                  "A reference entry needs an author, a year and a title at minimum. Anything shorter is a fragment, usually a stray note or a broken line.",
                  "Replace the fragment with the full reference for that source.",
                  ref.raw)
        if not ref.year:
            f.add("structure", "high", "S03", "No publication year",
                  "The year is the anchor of an author-date citation. Without it the reader cannot place the source in time and it cannot be cited in text.",
                  "Add the publication year right after the author list, in the position your style requires.",
                  ref.raw[:120])
        if not ref.authors:
            f.add("structure", "medium", "S04", "No author could be identified",
                  "Every reference needs a named author or organisation. If a source has none, credit the organisation or the title.",
                  "Prefix the entry with the author or organisation and make sure the name is followed by a year.",
                  ref.raw[:120])
        if not ref.title:
            f.add("structure", "high", "S05", "No title could be identified",
                  "The title tells the reader what the source actually is. Without it the entry is unusable.",
                  "Add the full title of the work after the author and year.",
                  ref.raw[:120])
        if not ref.container and not ref.publisher and not ref.url:
            f.add("structure", "medium", "S06", "No source, publisher or link",
                  "A reference has to point somewhere: a journal, a publisher or a URL.",
                  "Add the journal or book publisher, or the URL for anything online.",
                  ref.raw[:120])
        if ref.raw.rstrip().endswith((",", ";", "-")):
            f.add("structure", "low", "S07", "Entry ends with a dangling separator",
                  "A trailing comma or dash usually means the entry was pasted from a table and never finished.",
                  "Trim the trailing character and confirm the entry is complete.",
                  ref.raw[-60:])

    if style in NUMERIC_STYLES:
        numbers = [r.index for r in refs if r.index]
        if numbers:
            expected = list(range(1, len(numbers) + 1))
            if numbers != expected:
                f.add("structure", "high", "S08", "Reference numbers are not consecutive",
                      "IEEE numbers references by position. A gap or a duplicate means a citation points at the wrong source.",
                      "Renumber the list from 1 to " + str(len(numbers)) + " in the order the citations appear.",
                      ", ".join(str(n) for n in numbers))
    else:
        numbered = [r for r in refs if r.numeric_prefix]
        if numbered:
            f.add("structure", "medium", "S09", "Numbered entries in an author-date list",
                  "This style sorts and cites by author and year, so list numbers are not part of the format.",
                  "Remove the leading numbers from the list.",
                  numbered[0].raw[:80])

    keys = [r.sort_key for r in refs]
    if keys and all(keys) and style not in NUMERIC_STYLES:
        for i in range(1, len(keys)):
            if keys[i] and keys[i - 1] and keys[i] < keys[i - 1]:
                f.add("structure", "medium", "S10", "List is not in alphabetical order",
                      "Author-date styles sort the reference list alphabetically by the first author surname.",
                      "Re-sort the list alphabetically by first author surname.",
                      refs[i - 1].raw[:60] + "  ->  " + refs[i].raw[:60])
                break


def check_style(refs, style, f):
    for ref in refs:
        raw = ref.raw
        lower = raw.lower()

        if style in ("apa7", "harvard"):
            if not re.search(r"\((?:19|20)\d{2}[a-z]?\)", raw):
                f.add("style", "medium", "T01", "Year is not in parentheses",
                      "This style puts the publication year in parentheses immediately after the author list.",
                      "Move the year into parentheses directly after the author names.",
                      raw[:110])
        if style == "apa7":
            if re.search(r"\band\b", ref.author_raw) and "&" not in ref.author_raw:
                f.add("style", "medium", "T02", "Author list uses 'and' instead of '&'",
                      "APA joins the final author with an ampersand.",
                      "Replace the final 'and' with '&'.",
                      ref.author_raw[:90])
            if re.search(r"\bet\s+al\.", raw, re.I):
                f.add("style", "high", "T03", "'et al.' used inside the reference list",
                      "The reference list spells out every author. 'et al.' belongs in the in-text citation only.",
                      "List every author of the work in the reference entry.",
                      raw[:110])
            if re.search(r"retrieved from", lower):
                f.add("style", "medium", "T04", "'Retrieved from' is not used in APA 7",
                      "APA 7 dropped the 'Retrieved from' prefix before a URL.",
                      "Delete 'Retrieved from' and leave the URL or DOI.",
                      raw[:110])
            if re.search(r"\b(?:retrieved|accessed)\b", lower) and ref.doi:
                f.add("style", "low", "T05", "Retrieval date attached to a DOI source",
                      "A DOI resolves to a fixed version, so no retrieval date is needed.",
                      "Remove the retrieval date.",
                      raw[:110])
            if ref.type == "article" and not ref.issue and ref.volume:
                f.add("style", "medium", "T06", "Journal article has no issue number",
                      "APA requires the issue number in parentheses after the volume.",
                      "Add the issue number: volume(issue).",
                      raw[:110])
            if ref.type == "book" and not ref.publisher:
                f.add("style", "medium", "T07", "Book has no publisher",
                      "A book reference needs the name of the publisher.",
                      "Add the publisher name (APA 7 does not need the city).",
                      raw[:110])
            if re.search(r"(?<![A-Za-z])([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}):\s+[A-Z]", raw):
                f.add("style", "medium", "T08", "Publisher location included",
                      "APA 7 no longer uses the city before the publisher.",
                      "Remove the city and colon, leaving just the publisher name.",
                      raw[:110])
        if style == "harvard":
            if re.search(r"\band\b", ref.author_raw) and "&" not in ref.author_raw:
                f.add("style", "medium", "T02", "Author list uses 'and' instead of '&'",
                      "This style joins the final author with an ampersand.",
                      "Replace the final 'and' with '&'.",
                      ref.author_raw[:90])
            if re.search(r"\bet\s+al\.", raw, re.I):
                f.add("style", "high", "T03", "'et al.' used inside the reference list",
                      "The reference list spells out every author.",
                      "List every author in the reference entry.",
                      raw[:110])
        if style == "chicago17":
            if re.search(r"\bet\s+al\.", raw, re.I):
                f.add("style", "high", "T03", "'et al.' used inside the reference list",
                      "Chicago bibliography entries list up to ten authors by name.",
                      "List the authors in the reference entry.",
                      raw[:110])
            if re.search(r"retrieved from", lower):
                f.add("style", "medium", "T04", "'Retrieved from' is dated style",
                      "Chicago 17 uses 'accessed' with a date rather than 'retrieved from'.",
                      "Change the wording to 'accessed' with the date.",
                      raw[:110])
        if style in QUOTED_TITLE_STYLES and ref.title:
            quoted = title_is_quoted(raw, ref.title)
            if not quoted and ref.type in ("article", "chapter", "web"):
                f.add("style", "medium", "T09", "Title is not in quotation marks",
                      "This style puts the title of a short work in quotation marks and the container in italics.",
                      "Wrap the title in quotation marks.",
                      raw[:110])
        if style == "ieee":
            if ref.container and not ref.is_proceedings and not re.search(r"\bvol\.", raw, re.I):
                f.add("style", "medium", "T10", "IEEE entry has no 'vol.' label",
                      "IEEE spells the volume out as 'vol.' before the number.",
                      "Add 'vol. N' for the journal volume.",
                      raw[:110])
            if ref.pages and not re.search(r"\bpp?\.", raw, re.I):
                f.add("style", "medium", "T11", "IEEE page range not marked with 'pp.'",
                      "IEEE marks a page range with 'pp.'.",
                      "Add 'pp.' before the page range.",
                      raw[:110])
            if ref.year and not ref.month:
                f.add("style", "medium", "T12", "IEEE entry has no month",
                      "IEEE dates are month and year, for example 'Jun. 2020'.",
                      "Add the month of publication in its three letter form.",
                      raw[:110])
        if style == "mla9":
            if ref.type == "web" and not re.search(r"accessed", lower):
                f.add("style", "medium", "T13", "Web source has no access date",
                      "MLA wants an access date for sources that can change, such as web pages.",
                      "Add 'Accessed 12 Jan. 2021.' at the end of the entry.",
                      raw[:110])
            if ref.type == "web" and ref.year and not ref.month:
                f.add("style", "low", "T14", "Online source has no month in its date",
                      "MLA wants a full publication date for online sources where one is available.",
                      "Add the month and day of publication if the source gives them.",
                      raw[:110])
        if ref.doi:
            if not ref.doi_as_url and not ref.doi_prefixed:
                f.add("style", "low", "T15", "DOI is not written as a link or doi: prefix",
                      "A bare DOI string is easy to mangle. Write it as https://doi.org/10.xxxx/yyy.",
                      "Rewrite the DOI as https://doi.org/" + ref.doi,
                      raw[:110])
            if ref.doi_as_url and ref.url and ref.url.lower() != ("https://doi.org/" + ref.doi):
                f.add("style", "medium", "T16", "Both a DOI and a different URL are given",
                      "When a DOI exists the DOI is the stable identifier. Two links invite the reader to the wrong version.",
                      "Keep the DOI link and drop the duplicate URL.",
                      raw[:110])
            if not re.fullmatch(r"10\.\d{4,9}/\S+", ref.doi):
                f.add("style", "high", "T17", "DOI is malformed",
                      "A DOI always starts with 10. followed by a registrant code and a slash.",
                      "Check the DOI against the publisher record and correct it.",
                      ref.doi)
        if ref.title and len(ref.title) > 12 and ref.title == ref.title.upper():
            f.add("style", "low", "T18", "Title is written in all capitals",
                  "Titles are written in sentence case, not in block capitals.",
                  "Convert the title to sentence case.",
                  ref.title[:90])
        if ref.container and " " in ref.container and ref.container == ref.container.lower():
            f.add("style", "low", "T19", "Journal or publisher name is all lowercase",
                  "Container titles keep their capitalisation, usually title case.",
                  "Restore the proper capitalisation of the journal or publisher name.",
                  ref.container[:90])



def check_integrity(refs, intext, style, f, has_intext):
    if not has_intext:
        return
    used = set()
    for item in intext:
        if style in NUMERIC_STYLES:
            match = None
            for idx, ref in enumerate(refs):
                if ref.index == item.number:
                    match = idx
                    break
            if match is None:
                f.add("integrity", "critical", "I01", "Citation number " + str(item.number) + " has no reference",
                      "Every bracketed number in the text must point at a numbered entry in the reference list.",
                      "Add the missing entry to the list and renumber, or fix the citation number.",
                      item.raw)
            else:
                used.add(match)
            continue

        candidates = []
        for idx, ref in enumerate(refs):
            names = [a["surname"] for a in ref.authors]
            for s in item.surnames:
                if any(norm(n) == norm(s) for n in names):
                    candidates.append(idx)
                    break
        if not candidates:
            if item.year:
                f.add("integrity", "critical", "I01", "In-text citation has no matching reference",
                      "This citation points to a source that is not in the reference list. Readers and markers treat that as a missing source.",
                      "Add the reference entry for this source, or fix the citation.",
                      item.raw)
            else:
                f.add("integrity", "high", "I04", "In-text citation has no matching reference",
                      "This citation points to a source that does not appear in the reference list.",
                      "Add the reference entry, or remove the citation.",
                      item.raw)
            continue
        if item.year:
            exact = [i for i in candidates if refs[i].year[:4] == item.year[:4]]
            if exact:
                used.update(exact)
                for i in exact:
                    if refs[i].year != item.year and len(refs[i].year) == 5:
                        f.add("integrity", "medium", "I03", "Year suffix does not match the reference list",
                              "When several works share a year, the a / b suffixes must agree between the text and the list.",
                              "Make the year letter the same in the citation and in the reference entry.",
                              item.raw + "  vs  " + refs[i].raw[:60])
            else:
                used.update(candidates)
                f.add("integrity", "high", "I03", "Cited year does not match the reference list",
                      "The year in the text disagrees with the year in the reference entry, so the reader is sent to the wrong work.",
                      "Correct the year in the citation or in the reference entry so the two agree.",
                      item.raw + "  vs  " + refs[candidates[0]].raw[:70])
        else:
            used.update(candidates)

    for idx, ref in enumerate(refs):
        if idx not in used:
            f.add("integrity", "high", "I02", "Reference is never cited in the text",
                  "An entry that appears in the reference list but is never cited is padding. Markers check both directions.",
                  "Cite this source in the text, or remove it from the reference list.",
                  ref.raw[:100])

    seen = set()
    for item in intext:
        key = (norm(" ".join(item.surnames)), item.year, item.page, item.number)
        if key in seen:
            f.add("integrity", "low", "I06", "The same citation appears more than once",
                  "Repeating an identical citation is usually a copy and paste, and it can pull down the writing.",
                  "Keep one citation and rephrase the second mention.",
                  item.raw)
        else:
            seen.add(key)


def check_quality(refs, doc_type, f):
    cfg = DOC_TYPES.get(doc_type, DOC_TYPES["research_paper"])
    years = [int(r.year[:4]) for r in refs if r.year[:4].isdigit()]
    if years and cfg["freshness_years"]:
        cutoff = 2026 - cfg["freshness_years"]
        old = [y for y in years if y < cutoff]
        if len(old) > len(years) * 0.6:
            f.add("quality", "low", "Q01", "Most sources are more than " + str(cfg["freshness_years"]) + " years old",
                  "A literature base that is mostly old may miss the current state of the field.",
                  "Add recent sources so the review reflects the field now.",
                  str(len(old)) + " of " + str(len(years)) + " references are older than " + str(cutoff))
    articles = [r for r in refs if r.type == "article"]
    no_doi = [r for r in articles if not r.doi]
    if articles and len(no_doi) == len(articles) and cfg["needs_doi"]:
        f.add("quality", "medium", "Q02", "No journal article has a DOI",
              "A DOI is the fastest way for a reader to verify and retrieve a journal article.",
              "Add the DOI for each journal article.",
              no_doi[0].raw[:100] if no_doi else "")
    web = [r for r in refs if r.type == "web"]
    if cfg["scholarly_expected"] and refs and len(web) > len(refs) * 0.5:
        f.add("quality", "medium", "Q03", "More than half the sources are web pages",
              "For academic work, a reference list built mostly from web pages reads as unverified.",
              "Replace or supplement web sources with peer reviewed articles and books.",
              str(len(web)) + " of " + str(len(refs)) + " references are web sources")
    for ref in refs:
        if "wikipedia.org" in ref.raw.lower():
            f.add("quality", "high", "Q04", "Wikipedia used as a source",
                  "Wikipedia is a starting point for research, not a citable source in academic work.",
                  "Replace it with the underlying primary source that it cites.",
                  ref.raw[:100])
    publishers = {}
    for ref in refs:
        key = norm(ref.container or ref.publisher)
        if key:
            publishers[key] = publishers.get(key, 0) + 1
    for key, count in publishers.items():
        if refs and count > len(refs) * 0.6 and count >= 3:
            f.add("quality", "low", "Q05", "Most references come from a single outlet",
                  "A reference list dominated by one journal or publisher can hide a narrow reading.",
                  "Add sources from other outlets so the review is not one journal in disguise.",
                  key)
    for ref in refs:
        if ref.type == "web" and not ref.url:
            f.add("quality", "medium", "Q06", "Web source has no URL",
                  "Without a link the reader cannot find or check the page.",
                  "Add the URL of the page.",
                  ref.raw[:100])


def check_completeness(refs, doc_type, expected_override, f):
    cfg = DOC_TYPES.get(doc_type, DOC_TYPES["research_paper"])
    expected = expected_override or cfg["expected_refs"]
    if expected and len(refs) < expected:
        f.add("completeness", "low", "P01", "Fewer references than the document type expects",
              "A " + cfg["label"].lower() + " of this kind usually rests on at least " + str(expected) + " sources.",
              "Add further sources, or confirm that the smaller list is deliberate and justify it in the text.",
              str(len(refs)) + " references, expected about " + str(expected))
    for ref in refs:
        if ref.type == "web" and ref.url and not re.search(r"accessed|retrieved", ref.raw, re.I):
            f.add("completeness", "low", "P02", "Online source has no access date",
                  "Online sources change; an access date pins the version the writer actually read.",
                  "Add the access date for online sources.",
                  ref.raw[:100])
        if ref.type == "article" and ref.volume and not ref.pages:
            f.add("completeness", "medium", "P03", "Journal article has no page range",
                  "The page range lets a reader find the exact pages of the article.",
                  "Add the first and last page of the article.",
                  ref.raw[:100])
        if ref.type == "article" and ref.container and not ref.volume and not ref.is_proceedings:
            f.add("completeness", "medium", "P05", "Journal article has no volume number",
                  "The volume number is how a reader pulls the exact issue of a journal.",
                  "Add the volume number of the journal.",
                  ref.raw[:100])
        if ref.type == "article" and not ref.container:
            f.add("completeness", "medium", "P04", "Journal article has no journal name",
                  "Without the journal title the reader cannot place the article in a field.",
                  "Add the journal name.",
                  ref.raw[:100])


def check_duplicates(refs, f):
    seen = {}
    for idx, ref in enumerate(refs):
        key = None
        if ref.doi:
            key = "doi:" + norm(ref.doi)
        elif ref.title and ref.year:
            key = "ty:" + norm(ref.title) + "|" + ref.year[:4]
        if not key:
            continue
        if key in seen:
            f.add("structure", "critical", "S11", "The same source is listed twice",
                  "A duplicate entry inflates the reference list and suggests the source was never checked.",
                  "Delete one of the two entries and keep the most complete version.",
                  ref.raw[:100])
        else:
            seen[key] = idx
    for i in range(len(refs)):
        for j in range(i + 1, len(refs)):
            a, b = refs[i], refs[j]
            if not (a.year and b.year and a.authors and b.authors):
                continue
            if norm(a.authors[0]["surname"]) != norm(b.authors[0]["surname"]):
                continue
            if a.year[:4] != b.year[:4]:
                continue
            if a.container and b.container and norm(a.container) == norm(b.container):
                if norm(a.title) != norm(b.title):
                    f.add("structure", "medium", "S12", "Two different works with the same author and year",
                          "Same author, same year and same outlet usually means one work is cited twice under two titles, or a duplicate entry under a different name.",
                          "Check both entries and keep only the one that matches the work you read.",
                          a.raw[:70] + "  ||  " + b.raw[:70])
                    break


# --------------------------------------------------------------- scoring

def score_axes(findings, profile):
    weights = PROFILES[profile]["weights"]
    axes = {}
    for key, label, desc in AXIS_DEFS:
        penalty = findings.penalty(key)
        score = max(0.0, 100.0 - penalty)
        axes[key] = {
            "key": key,
            "label": label,
            "description": desc,
            "score": round(score, 1),
            "penalty": round(penalty, 1),
            "weight": weights[key],
            "findings": len(findings.by_axis(key)),
        }
    return axes


def apply_caps(axes, findings, refs, has_intext):
    caps = []

    def cap(reason, axis_key, ceiling, overall_ceiling=None):
        entry = {
            "reason": reason,
            "axis": axis_key,
            "ceiling": ceiling,
            "overall_ceiling": overall_ceiling,
            "applied": False,
        }
        caps.append(entry)
        if axis_key and axes[axis_key]["score"] > ceiling:
            axes[axis_key]["score"] = float(ceiling)
            axes[axis_key]["capped"] = True

    if not refs:
        cap("No references found in the list", "structure", 0.0, 0.0)
        overall = 0.0
        return caps, overall

    missing_year = sum(1 for r in refs if not r.year)
    if missing_year:
        cap(str(missing_year) + " reference(s) have no year", "completeness", 45.0, 60.0)

    missing_ref = [f for f in findings.items if f["code"] == "I01"]
    if missing_ref:
        cap(str(len(missing_ref)) + " in-text citation(s) have no reference entry", "integrity", 40.0, 55.0)

    dupes = [f for f in findings.items if f["code"] == "S11"]
    if dupes:
        cap("Duplicate reference entries present", "structure", 35.0, 48.0)

    etal = [f for f in findings.items if f["code"] == "T03"]
    if etal:
        cap("'et al.' used in the reference list", "style", 45.0, 72.0)

    uncited = [f for f in findings.items if f["code"] == "I02"]
    if uncited and has_intext:
        cap(str(len(uncited)) + " reference(s) are never cited", "integrity", 55.0, 72.0)

    numeric_mix = [f for f in findings.items if f["code"] == "S09"]
    if numeric_mix:
        cap("List is numbered but the style is author-date", "style", 40.0, 58.0)

    total = 0.0
    for key, _label, _desc in AXIS_DEFS:
        total += axes[key]["score"] * axes[key]["weight"]
    overall = round(total / 100.0, 1)
    for entry in caps:
        if entry["overall_ceiling"] is not None and overall > entry["overall_ceiling"]:
            overall = entry["overall_ceiling"]
            entry["applied"] = True
    return caps, overall


def verdict_for(score):
    for threshold, key, label in VERDICT_BANDS:
        if score >= threshold:
            return key, label
    return "not_ready", "Not citation ready"


def build_fix_plan(findings, axes):
    plan = []
    ordered = sorted(
        findings.items,
        key=lambda f: (SEVERITY_ORDER[f["severity"]], -SEVERITY_PENALTY[f["severity"]]),
    )
    seen_codes = set()
    for f in ordered:
        if f["code"] in seen_codes:
            continue
        seen_codes.add(f["code"])
        weight = axes[f["axis"]]["weight"]
        gain = round(SEVERITY_PENALTY.get(f["severity"], 0.0) * weight / 100.0, 1)
        plan.append({
            "title": f["title"],
            "axis": f["axis"],
            "axis_label": axes[f["axis"]]["label"],
            "severity": f["severity"],
            "why": f["why"],
            "fix": f["fix"],
            "evidence": f["evidence"],
            "gain": gain,
        })
    return plan



# --------------------------------------------------------------- formatting

def authors_apa(authors):
    names = []
    for a in authors:
        surname = a["surname"]
        given = a.get("given", "")
        initials = " ".join([w[0] + "." for w in re.findall(r"[A-Za-z]+", given)]) if given else ""
        names.append((surname + ", " + initials).strip(", "))
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + ", & " + names[-1]


def authors_ieee(authors):
    names = []
    for a in authors:
        initials = re.sub(r"\s+", " ", a.get("given", "")).strip()
        names.append((initials + " " + a["surname"]).strip())
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return names[0] + " and " + names[1]
    return ", ".join(names[:-1]) + ", and " + names[-1]


def authors_plain(authors):
    names = []
    for a in authors:
        given = a.get("given", "")
        names.append((given + " " + a["surname"]).strip())
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return names[0] + " and " + names[1]
    return ", ".join(names[:-1]) + ", and " + names[-1]


def format_reference(ref, style):
    year = ref.year[:4] if ref.year else "n.d."
    pages = ref.pages.replace("-", "\u2013") if ref.pages else ""
    doi_url = ("https://doi.org/" + ref.doi) if ref.doi else ""
    url = ref.url or doi_url

    if style == "apa7":
        parts = []
        auth = authors_apa(ref.authors)
        if auth:
            parts.append(auth + " (" + year + ").")
        if ref.title:
            parts.append(ref.title.rstrip(".") + ".")
        if ref.container:
            if ref.volume:
                seg = ref.container.rstrip(".,") + ", " + ref.volume
                if ref.issue:
                    seg += "(" + ref.issue + ")"
                if pages:
                    seg += ", " + pages
                parts.append(seg + ".")
            else:
                parts.append(ref.container.rstrip(".,") + ".")
        elif ref.publisher:
            parts.append(ref.publisher.rstrip(".") + ".")
        if doi_url:
            parts.append(doi_url)
        elif url:
            parts.append(url)
        return " ".join(parts)

    if style == "mla9":
        parts = []
        auth = authors_plain(ref.authors)
        if auth:
            parts.append(auth.rstrip(".") + ".")
        if ref.title:
            if ref.type in ("article", "chapter", "web"):
                parts.append('"' + ref.title.rstrip(".") + '."')
            else:
                parts.append(ref.title.rstrip(".") + ".")
        seg = ref.container.rstrip(".,")
        if ref.volume:
            seg += ", vol. " + ref.volume
        if ref.issue:
            seg += ", no. " + ref.issue
        if year != "n.d.":
            seg += ", " + year
        if pages:
            seg += ", pp. " + pages
        if seg.strip(", "):
            parts.append(seg.strip(", ") + ".")
        if ref.publisher and not ref.container:
            parts.append(ref.publisher.rstrip(".") + ",")
        if url:
            parts.append(url + ".")
        return " ".join(parts)

    if style == "chicago17":
        parts = []
        auth = authors_plain(ref.authors)
        if auth:
            parts.append(auth.rstrip(".") + ".")
        if year != "n.d.":
            parts.append(year + ".")
        if ref.title:
            if ref.type in ("article", "chapter", "web"):
                parts.append('"' + ref.title.rstrip(".") + '."')
            else:
                parts.append(ref.title.rstrip(".") + ".")
        seg = ref.container.rstrip(".,")
        if ref.volume:
            seg += " " + ref.volume
        if ref.issue:
            seg += ", no. " + ref.issue
        if seg.strip(" ,"):
            seg = seg.strip(" ,")
            if year != "n.d.":
                seg += " (" + year + ")"
            parts.append(seg + ".")
        if ref.publisher and not ref.container:
            parts.append(ref.publisher.rstrip(".") + ".")
        if pages:
            parts.append(pages + ".")
        if doi_url:
            parts.append(doi_url + ".")
        elif url:
            parts.append(url + ".")
        return " ".join(parts)

    if style == "ieee":
        parts = []
        auth = authors_ieee(ref.authors)
        if auth:
            parts.append(auth + ",")
        if ref.title:
            parts.append('"' + ref.title.rstrip(".") + ',"')
        seg = ref.container.rstrip(".,")
        if ref.volume:
            seg += ", vol. " + ref.volume
        if ref.issue:
            seg += ", no. " + ref.issue
        if pages:
            seg += ", pp. " + pages
        if seg.strip(", "):
            parts.append(seg.strip(", ") + ",")
        date = ""
        if ref.month:
            date = MONTHS.get(ref.month, ref.month.title()) + " " + year
        elif year != "n.d.":
            date = year
        if date:
            parts.append(date + ".")
        if doi_url:
            parts.append(doi_url + ".")
        elif url:
            parts.append(url + ".")
        return " ".join(parts)

    parts = []
    auth = authors_apa(ref.authors)
    if auth:
        parts.append(auth + " (" + year + ")")
    if ref.title:
        parts.append("'" + ref.title.rstrip(".") + "',")
    seg = ref.container.rstrip(".,")
    if ref.volume:
        seg += ", " + ref.volume
        if ref.issue:
            seg += "(" + ref.issue + ")"
    if pages:
        seg += ", pp. " + pages
    if seg.strip(", "):
        parts.append(seg.strip(", ") + ".")
    if ref.publisher and not ref.container:
        parts.append(ref.publisher.rstrip(".") + ".")
    if ref.doi:
        parts.append("doi: " + ref.doi + ".")
    elif url:
        parts.append(url + ".")
    return " ".join(parts)


def format_bibliography(refs, style):
    lines = []
    for i, ref in enumerate(refs):
        text = format_reference(ref, style)
        if style == "ieee":
            lines.append("[" + str(i + 1) + "] " + text)
        else:
            lines.append(text)
    return "\n".join(lines)


# --------------------------------------------------------------- exports

def bibtex_type(ref):
    return {
        "article": "article",
        "book": "book",
        "chapter": "incollection",
        "thesis": "phdthesis",
        "report": "techreport",
        "web": "misc",
    }.get(ref.type, "misc")


def bibtex_key(ref):
    surname = norm(ref.authors[0]["surname"]).replace(" ", "") if ref.authors else "anon"
    year = ref.year[:4] if ref.year else "nd"
    word = ""
    for w in norm(ref.title).split():
        if len(w) > 3:
            word = w
            break
    return (surname or "anon") + year + (word or "work")


def export_bibtex(refs):
    out = []
    for ref in refs:
        entry = {
            "author": " and ".join([
                (a["surname"] + ", " + a.get("given", "")).strip(", ")
                for a in ref.authors
            ]),
            "title": ref.title,
            "year": ref.year[:4] if ref.year else "",
            "journal": ref.container if ref.type == "article" else "",
            "booktitle": ref.container if ref.type == "chapter" else "",
            "publisher": ref.publisher,
            "volume": ref.volume,
            "number": ref.issue,
            "pages": ref.pages.replace("\u2013", "-"),
            "doi": ref.doi,
            "url": ref.url,
        }
        out.append("@" + bibtex_type(ref) + "{" + bibtex_key(ref) + ",")
        for k in ("author", "title", "journal", "booktitle", "publisher", "volume", "number", "pages", "doi", "url"):
            if entry.get(k):
                out.append("  " + k + " = {" + str(entry[k]).replace("{", "").replace("}", "") + "},")
        out.append("}")
        out.append("")
    return "\n".join(out)


RIS_TYPE = {
    "article": "JOUR",
    "book": "BOOK",
    "chapter": "CHAP",
    "thesis": "THES",
    "report": "RPRT",
    "web": "ELEC",
}


def export_ris(refs):
    out = []
    for ref in refs:
        out.append("TY  - " + RIS_TYPE.get(ref.type, "GEN"))
        for a in ref.authors:
            out.append("AU  - " + (a["surname"] + ", " + a.get("given", "")).strip(", "))
        if ref.title:
            out.append("TI  - " + ref.title)
        if ref.container:
            out.append("T2  - " + ref.container)
        if ref.year:
            out.append("PY  - " + ref.year[:4])
        if ref.volume:
            out.append("VL  - " + ref.volume)
        if ref.issue:
            out.append("IS  - " + ref.issue)
        if ref.pages:
            bits = re.split(r"[-–]", ref.pages)
            if bits[0]:
                out.append("SP  - " + bits[0].strip())
            if len(bits) > 1 and bits[1]:
                out.append("EP  - " + bits[1].strip())
        if ref.publisher:
            out.append("PB  - " + ref.publisher)
        if ref.doi:
            out.append("DO  - " + ref.doi)
        if ref.url:
            out.append("UR  - " + ref.url)
        out.append("ER  - ")
        out.append("")
    return "\n".join(out)


def export_checklist_csv(findings):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["axis", "severity", "code", "finding", "evidence", "fix"])
    for f in findings:
        writer.writerow([
            f["axis"], f["severity"], f["code"], f["title"],
            (f["evidence"] or "").replace("\n", " "), f["fix"],
        ])
    return buf.getvalue()


def export_markdown(review):
    out = []
    out.append("# Citation review - " + review["style_label"])
    out.append("")
    out.append("**Score:** " + str(review["score"]) + "/100 - " + review["verdict_label"])
    out.append("")
    out.append("| Axis | Score | Weight | Findings |")
    out.append("| --- | --- | --- | --- |")
    for key, label, _d in AXIS_DEFS:
        ax = review["axes"][key]
        out.append("| " + label + " | " + str(ax["score"]) + " | " + str(ax["weight"]) + "% | " + str(ax["findings"]) + " |")
    out.append("")
    if review["caps"]:
        out.append("## Structural caps applied")
        out.append("")
        for c in review["caps"]:
            out.append("- " + c["reason"] + " (axis ceiling " + str(c["ceiling"]) + ")")
        out.append("")
    out.append("## Findings")
    out.append("")
    for f in review["findings"]:
        out.append("### [" + f["severity"].upper() + "] " + f["title"])
        out.append("")
        out.append("- Axis: " + f["axis"])
        out.append("- Evidence: " + (f["evidence"] or "").strip())
        out.append("- Why it matters: " + f["why"])
        out.append("- Fix: " + f["fix"])
        out.append("")
    out.append("## Fix plan")
    out.append("")
    for i, step in enumerate(review["fix_plan"], 1):
        out.append(str(i) + ". **" + step["title"] + "** (+" + str(step["gain"]) + " points) - " + step["fix"])
    out.append("")
    out.append("## Reformatted bibliography (" + review["style_label"] + ")")
    out.append("")
    out.append(review["formatted_bibliography"])
    out.append("")
    return "\n".join(out)


def export_json(review):
    return json.dumps(review, indent=2, ensure_ascii=False, default=str)


# --------------------------------------------------------------- main entry

def build_notes(refs, intext, style, has_intext):
    notes = []
    if not refs:
        notes.append("No reference entries were found. Paste a reference list into the [References] block.")
        return notes
    if not has_intext:
        notes.append("No in-text citations were supplied, so the reference list could not be checked against the text. Add an [In-text] block to test the match both ways.")
    if style in NUMERIC_STYLES:
        notes.append("This style cites by number, so the list must stay in the order the citations appear.")
    else:
        notes.append("This style cites by author and year, so the list should be sorted alphabetically.")
    unresolved = len([r for r in refs if r.type == "unknown" or not r.title])
    if unresolved:
        notes.append(str(unresolved) + " entr(y/ies) could not be fully parsed. Reformat those by hand or check the text for stray characters.")
    return notes


def review_brief(brief_text, style=None, profile=None, doc_type=None):
    meta, intext_text, refs_text = parse_brief(brief_text)
    style = resolve_style(style or meta.get("style", ""))
    profile = (profile or meta.get("profile") or "general").strip().lower()
    if profile not in PROFILES:
        profile = "general"
    doc_type = (doc_type or meta.get("doc_type") or meta.get("type") or "research_paper").strip().lower()
    if doc_type not in DOC_TYPES:
        doc_type = "research_paper"

    expected_override = meta.get("expected_refs") or meta.get("expected_references")
    try:
        expected_override = int(expected_override) if expected_override else None
    except (TypeError, ValueError):
        expected_override = None

    ref_lines = [ln for ln in refs_text.splitlines() if ln.strip()]
    refs = [parse_reference(ln, style) for ln in ref_lines]
    intext = parse_intext(intext_text, style)
    has_intext = bool(intext_text.strip())

    findings = Findings()
    check_duplicates(refs, findings)
    check_structure(refs, style, findings)
    check_style(refs, style, findings)
    check_integrity(refs, intext, style, findings, has_intext)
    check_quality(refs, doc_type, findings)
    check_completeness(refs, doc_type, expected_override, findings)

    axes = score_axes(findings, profile)
    caps, overall = apply_caps(axes, findings, refs, has_intext)
    verdict, verdict_label = verdict_for(overall)
    plan = build_fix_plan(findings, axes)

    ref_dicts = []
    for ref in refs:
        d = asdict(ref)
        d["formatted"] = format_reference(ref, style)
        d["surnames"] = [a["surname"] for a in ref.authors]
        ref_dicts.append(d)

    return {
        "style": style,
        "style_label": STYLE_LABELS[style],
        "profile": profile,
        "profile_label": PROFILES[profile]["label"],
        "doc_type": doc_type,
        "doc_type_label": DOC_TYPES[doc_type]["label"],
        "meta": meta,
        "score": overall,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "axes": axes,
        "caps": caps,
        "findings": sorted(
            findings.items,
            key=lambda f: (SEVERITY_ORDER[f["severity"]], f["axis"], f["code"]),
        ),
        "fix_plan": plan,
        "references": ref_dicts,
        "in_text": [asdict(i) for i in intext],
        "formatted_bibliography": format_bibliography(refs, style),
        "stats": {
            "reference_count": len(refs),
            "in_text_count": len(intext),
            "article_count": len([r for r in refs if r.type == "article"]),
            "book_count": len([r for r in refs if r.type == "book"]),
            "web_count": len([r for r in refs if r.type == "web"]),
            "with_doi": len([r for r in refs if r.doi]),
            "with_url": len([r for r in refs if r.url]),
            "finding_count": len(findings.items),
            "critical_count": len([f for f in findings.items if f["severity"] == "critical"]),
            "high_count": len([f for f in findings.items if f["severity"] == "high"]),
        },
        "notes": build_notes(refs, intext, style, has_intext),
    }


def samples_list():
    return [
        ("apa_clean", "APA 7 - clean research paper (control)"),
        ("apa_messy", "APA 7 - mixed styles, duplicates, orphan citations"),
        ("mla_humanities", "MLA 9 - literature essay"),
        ("ieee_engineering", "IEEE - engineering paper"),
        ("harvard_thesis", "Harvard - social science thesis"),
        ("chicago_history", "Chicago 17 - history article"),
    ]



class RefView:
    """Attribute view over a serialised reference dict."""

    def __init__(self, data):
        self.__dict__.update(data)


def refs_from_review(review):
    return [RefView(d) for d in review.get("references", [])]


def export_bibtex_review(review):
    return export_bibtex(refs_from_review(review))


def export_ris_review(review):
    return export_ris(refs_from_review(review))
