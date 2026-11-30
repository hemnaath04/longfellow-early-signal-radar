"""Freeze the radar into a static site for GitHub Pages.

    uv run python scripts/build_static.py            # write site/
    uv run python scripts/build_static.py --prerun   # first run the research agent on
                                                     # every filing that has no saved run

The static copy reads JSON files instead of the API. Live re-runs and labeling
need the local server, so the page hides those controls when data-static="1".
"""
from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from wlq.app import app  # noqa: E402
from wlq.db import connect  # noqa: E402

MODEL = "gpt-6-luna"
GETS = ["radar", "permit_eval", "labels", "human_eval", "market", "costs", "sources", "profile", "lookalike"]
OUT = ROOT / "site" / "early-signal-radar"  # nested so a local server on site/ mimics the Pages subpath
STATIC = ROOT / "src" / "wlq" / "static"


def prerun(client: TestClient) -> None:
    keys = [c["item_key"] for c in client.get("/api/radar").json()["candidates"]]

    def one(k: str) -> str:
        r = client.post("/api/deep_dive", json={"item_key": k, "model": MODEL}).json()
        return f"{k} {'ERROR ' + str(r.get('error') or r.get('detail')) if r.get('error') or r.get('detail') else 'ok'}"

    with ThreadPoolExecutor(4) as ex:
        for line in ex.map(one, keys):
            print(line, flush=True)


def build(client: TestClient) -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "api").mkdir(parents=True)
    for name in GETS:
        r = client.get(f"/api/{name}")
        r.raise_for_status()
        (OUT / "api" / f"{name}.json").write_text(json.dumps(r.json(), separators=(",", ":")))
    conn = connect()
    runs = {row["item_key"]: {**json.loads(row["result"]), "cached_at": row["ran_at"]}
            for row in conn.execute("SELECT item_key, result, ran_at FROM agent_runs WHERE model=?", (MODEL,))}
    (OUT / "api" / "agent_runs.json").write_text(json.dumps(runs, separators=(",", ":"), default=str))
    html = (STATIC / "radar.html").read_text()
    assert '<html lang="en">' in html
    (OUT / "index.html").write_text(html.replace('<html lang="en">', '<html lang="en" data-static="1">', 1))
    shutil.copy(STATIC / "map3d.js", OUT / "map3d.js")
    (OUT / ".nojekyll").write_text("")
    print(f"{OUT.relative_to(ROOT)} written: {len(GETS)} API snapshots, {len(runs)} saved agent runs")


if __name__ == "__main__":
    with TestClient(app) as c:
        if "--prerun" in sys.argv:
            prerun(c)
        build(c)
