"""Ingest Falmouth Conservation Commission agendas into SQLite.

Each agenda item reads like:
  "<Applicant>, 252 Menauhant Road, Falmouth, MA – For permission to raze and rebuild ..."
We keep the address and the project text, and drop the applicant name.
"""
from __future__ import annotations

import io
import re
import sqlite3
import time

import pdfplumber

from .config import RAW, client, require_licensed
from .db import connect

BASE = "https://www.falmouthma.gov"
CAT_CONCOM = 24
RAW_DIR = RAW / "falmouth_concom"
RAW_DIR.mkdir(parents=True, exist_ok=True)

# "..., 123 Some Road, Falmouth, MA – For permission to ..."  (also East/North/West Falmouth, Woods Hole, etc.)
ITEM_RE = re.compile(
    r"(?P<pre>[^\n]*?),\s*(?P<addr>\d+[A-Za-z]?(?:\s*[-&]\s*\d+[A-Za-z]?)?\s+[A-Z][\w.' ]+?),\s*"
    r"(?P<village>(?:East |West |North )?Falmouth|Woods Hole|Waquoit|Teaticket|Hatchville|Sippewissett|Quissett|Menauhant)"
    r",?\s*(?:MA|Massachusetts)?\s*[–—-]\s*(?P<desc>.+?)(?=\n\s*(?:[A-Z][^\n]{0,80},\s*\d+[A-Za-z]?\s+[A-Z])|\n\s*\d+\.\s|\n\s*[IVX]+\.|\Z)",
    re.S,
)
DEP_RE = re.compile(r"(?:DEP|SE)\s*#?\s*(\d{2}\s*-\s*\d{3,5})")


def list_agendas(years=(2025, 2026)) -> list[tuple[str, str]]:
    """Return [(agenda_id, meeting_date_iso)] for the ConCom category."""
    out: dict[str, str] = {}
    with client() as c:
        for y in years:
            r = c.post(
                f"{BASE}/AgendaCenter/UpdateCategoryList",
                data={"year": y, "catID": CAT_CONCOM, "startDate": "", "endDate": "", "term": "", "prevVersionScreen": "false"},
            )
            r.raise_for_status()
            for aid in re.findall(r"/AgendaCenter/ViewFile/Agenda/_(\d{8}-\d+)", r.text):
                mmddyyyy = aid.split("-")[0]
                out[aid] = f"{mmddyyyy[4:]}-{mmddyyyy[:2]}-{mmddyyyy[2:4]}"
            time.sleep(1)
    return sorted(out.items(), key=lambda kv: kv[1])


def fetch_pdf(aid: str) -> bytes | None:
    path = RAW_DIR / f"{aid}.pdf"
    if path.exists():
        return path.read_bytes()
    with client() as c:
        r = c.get(f"{BASE}/AgendaCenter/ViewFile/Agenda/_{aid}")
    time.sleep(1)  # be polite
    if r.status_code != 200 or "pdf" not in r.headers.get("content-type", ""):
        return None
    path.write_bytes(r.content)
    return r.content


def pdf_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages)


PAGE_RE = re.compile(r"Page \d+ of \d+")
# Section headers like "CONTINUED REQUESTS FOR DETERMINATION OF APPLICABILITY" glued onto the end of an item.
TRAILING_HEADER_RE = re.compile(r"(?:\s+(?:[A-Z]{2,}|OF|A|AN|THE|TO|UNDER|FOR|ON)\b)+\s*$")


def _clean_text(text: str) -> str:
    text = text.replace("", "\n").replace("•", "\n")
    return PAGE_RE.sub(" ", text)


def parse_items(text: str) -> list[dict]:
    items = []
    for m in ITEM_RE.finditer(_clean_text(text)):
        desc = " ".join(m.group("desc").split())
        desc = desc.split(" Board will consider")[0]
        desc = TRAILING_HEADER_RE.sub("", desc).strip()
        if len(desc) < 15:
            continue
        addr = " ".join(m.group("addr").split())
        dep = DEP_RE.search(m.group("pre") + " " + desc)
        items.append(
            {
                "address": addr,
                "village": m.group("village"),
                "description": desc[:1200],
                "dep_number": dep.group(1).replace(" ", "") if dep else None,
            }
        )
    return items


def ingest(years=(2025, 2026), limit: int | None = None) -> dict:
    require_licensed("falmouth_concom")
    conn = connect()
    agendas = list_agendas(years)
    if limit:
        agendas = agendas[-limit:]
    n_items = n_pdfs = 0
    for aid, date in agendas:
        data = fetch_pdf(aid)
        if not data:
            continue
        n_pdfs += 1
        url = f"{BASE}/AgendaCenter/ViewFile/Agenda/_{aid}"
        for it in parse_items(pdf_text(data)):
            try:
                conn.execute(
                    "INSERT INTO filings(source, meeting_date, agenda_id, address, village, description, dep_number, source_url)"
                    " VALUES('falmouth_concom',?,?,?,?,?,?,?)",
                    (date, aid, it["address"], it["village"], it["description"], it["dep_number"], url),
                )
                n_items += 1
            except sqlite3.IntegrityError:
                pass  # same item repeated on an amended agenda for the same meeting
        conn.commit()
    return {"agendas": len(agendas), "pdfs": n_pdfs, "items_inserted": n_items}


if __name__ == "__main__":
    import json
    import sys

    lim = int(sys.argv[1]) if len(sys.argv) > 1 else None
    print(json.dumps(ingest(limit=lim), indent=2))


# Agenda text sometimes runs past the item into the next section header, a signature line, or the next
# enforcement item (which can start with a person's name). Cut at those markers before anything is shown or sent.
_TAIL_RE = re.compile(r"\s*(?:OTHER BUSINESS|CONTINUED (?:HEARINGS?|NOTICES?|REQUESTS?)|NOTICES? OF INTENT|REQUESTS? FOR|By Order of|"
                      r"ENFORCEMENT|Page \d+ of \d+|\bAMENDED\b).*$", re.S)
_ENF_RE = re.compile(r"^(.*?within (?:the )?(?:buffer to a coastal bank|Conservation jurisdiction|a resource area)[^.]*\.).*$", re.S | re.I)


_NEXT_ITEM_RE = re.compile(r"(?<=\.)\s+[^.]*?,\s*\d+[A-Za-z]?\s+[A-Z][^,]{2,40},\s*(?:(?:East|West|North) )?"
                           r"(?:Falmouth|Woods Hole|Waquoit|Teaticket|Hatchville)\b.*$", re.S)


_FIRST_SENTENCE_RE = re.compile(r"^.*?[a-z)\d]\.(?=\s|$)", re.S)


def clean_description(text: str) -> str:
    """Keep the item's own sentence only: agenda items are one sentence, and whatever follows the first full stop
    belongs to the next item or header (and can start with a person's or trust's name)."""
    t = " ".join((text or "").split())
    m = _FIRST_SENTENCE_RE.match(t)
    t = m.group(0) if m else t
    t = _NEXT_ITEM_RE.sub("", t)
    t = _TAIL_RE.sub("", t)
    t = _ENF_RE.sub(r"\1", t)
    return t.strip()
