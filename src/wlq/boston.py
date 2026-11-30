"""Ingest Boston's Approved Building Permits (data.boston.gov, PDDL) for the last 24 months.

The published resource download (a CSV) is streamed and filtered on the fly; the full file is never
written to disk. robots.txt disallows data.boston.gov/api/ and /datastore/, so those are not used.
The applicant column (often a person) is dropped and never stored. `comments` holds the real scope text
("renovate kitchen and two baths...") and is kept because it is what the model reads; it is shown truncated.
Only residential occupancy types are kept.

  uv run python -m wlq.boston
"""
from __future__ import annotations

import csv
import io
import re
import sys
from datetime import date, timedelta

from .config import client, require_licensed
from .db import connect

CSV_URL = ("https://data.boston.gov/dataset/cd1ec3ff-6ebf-4a65-af68-8329eceab740/resource/"
           "6ddcd912-32a0-43df-9908-63574f8c7e77/download")
RESIDENTIAL = {"1-2FAM", "1-3FAM", "1-4FAM", "Multi"}
KEEP = ["permitnumber", "worktype", "permittypedescr", "description", "declared_valuation", "issued_date",
        "status", "occupancytype", "sq_feet", "zip", "city", "parcel_id", "lat", "long"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS boston_permits (
    permitnumber TEXT PRIMARY KEY, worktype TEXT, permittypedescr TEXT, description TEXT, comments TEXT,
    declared_valuation REAL, issued_date TEXT, status TEXT, occupancytype TEXT, sq_feet REAL,
    zip TEXT, neighborhood TEXT, parcel_id TEXT, lat REAL, lon REAL,
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS bp_issued ON boston_permits(issued_date);
"""


def _money(s: str) -> float | None:
    s = re.sub(r"[^\d.]", "", s or "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def _num(s: str) -> float | None:
    try:
        return float(s) if s not in (None, "") else None
    except ValueError:
        return None


def ingest(months: int = 24) -> dict:
    require_licensed("boston_permits")
    cutoff = (date.today() - timedelta(days=round(months * 30.44))).isoformat()
    conn = connect()
    conn.executescript(SCHEMA)
    seen = kept = 0
    with client(timeout=600).stream("GET", CSV_URL) as r:
        r.raise_for_status()
        reader = csv.DictReader(io.TextIOWrapper(_ByteIter(r.iter_bytes()), encoding="utf-8", errors="replace", newline=""))
        rows = []
        for row in reader:
            seen += 1
            issued = (row.get("issued_date") or "")[:10]
            if issued < cutoff or row.get("occupancytype") not in RESIDENTIAL:
                continue
            rows.append((row["permitnumber"], row.get("worktype"), row.get("permittypedescr"), (row.get("description") or "").strip(),
                         (row.get("comments") or "").strip()[:1500],
                         _money(row.get("declared_valuation")), issued, row.get("status"), row.get("occupancytype"),
                         _num(row.get("sq_feet")), (row.get("zip") or "").strip()[:5].zfill(5) if row.get("zip") else None,
                         row.get("city"), row.get("parcel_id"), _num(row.get("lat")), _num(row.get("long"))))
            kept += 1
            if len(rows) >= 5000:
                _write(conn, rows)
                rows = []
        _write(conn, rows)
    conn.commit()
    return {"rows_seen": seen, "rows_kept": kept, "cutoff": cutoff}


def _write(conn, rows):
    conn.executemany(
        "INSERT OR REPLACE INTO boston_permits(permitnumber, worktype, permittypedescr, description, comments, declared_valuation,"
        " issued_date, status, occupancytype, sq_feet, zip, neighborhood, parcel_id, lat, lon) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows)


class _ByteIter(io.RawIOBase):
    """Adapt an iterator of byte chunks to a readable file object for csv."""

    def __init__(self, it):
        self._it, self._buf = it, b""

    def readable(self):
        return True

    def readinto(self, b):
        while not self._buf:
            try:
                self._buf = next(self._it)
            except StopIteration:
                return 0
        n = min(len(b), len(self._buf))
        b[:n], self._buf = self._buf[:n], self._buf[n:]
        return n


if __name__ == "__main__":
    print(ingest(int(sys.argv[1]) if len(sys.argv) > 1 else 24))
