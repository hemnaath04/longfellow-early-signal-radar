# Longfellow Early-Signal Radar

A working prototype that finds big home projects (teardowns, rebuilds, additions) in public records **before a building permit exists**, ranks them for Longfellow Design Build, and measures whether each AI step is worth what it costs.

- **Live demo (read-only):** https://hemnaath04.github.io/early-signal-radar/
- **This repo:** the full pipeline, the evals and the app (Python, FastAPI, SQLite, MapLibre).

It uses only public data, collects no owner or applicant names, and sends nothing to anyone. Every number below can be rebuilt from the code and the sources listed at the end.

---

## Why Falmouth, and why before the permit

By the time a building permit is public, the plans are drawn and the builder is usually chosen. In Falmouth, MA, any work near wetlands or the shore has to go to the **Conservation Commission** first, and its agendas are public. A filing to raze and rebuild a house, build a new one or add on is the earliest public sign of a big project.

Falmouth is also Longfellow's strongest town: **5 of its 13 published projects** are there, counting Woods Hole ([longfellowdb.com](https://www.longfellowdb.com/)).

## What it does

| Step | Who does it | What happens |
|---|---|---|
| 1. Collect | code | 854 agenda items (Jan 8 2025 to Dec 2 2026) parsed from the Town's agenda PDFs, merged into **513 distinct filings** |
| 2. Filter | code | Two word lists drop the obvious non-projects (docks, septic, plantings): **312 dropped for free** |
| 3. Read | AI (`gpt-6-luna`) | The model reads the **201** filings code could not settle and returns a fixed form: scope, fit (strong / possible / none) and one sentence quoting the filing. Total cost **$0.02** |
| 4. Look up | code | Each lead's property record (MassGIS) and flood zone (FEMA) |
| 5. Rank | code | A plain sum of points, every point with its reason (see [Scoring](#how-the-scores-work)) → **129 leads, 95 strong** (at 82 properties) |
| 6. Research | AI agent | For any lead, the model picks which of 4 tools to call (property record, flood zone, filing history, Longfellow's comparable projects) and writes a brief. **Code then checks every number in the brief against what the tools returned** |
| 7. Market map | code | Boston ZIP codes by $250K+ home permits (575 permits, $860M declared in 12 months) and a density layer of Falmouth homes that look like Longfellow's past rebuilds |

Everything a model wrote or judged is shown in a different color from what code counted, so a reader always knows which is which.

## Results

### Is the AI worth paying for? (400 real Boston permits)

Each approach read the same 400 City of Boston residential permits with the cost hidden and said whether the job was **$250,000 or more**. The answer key is the **City's own declared cost**, so no label was written by me or by a model. The sample is 200 jobs at $250K+, 100 under $100K and 100 "near misses" at $100K–249K, drawn with a fixed seed.

| Approach | Precision | Recall | F1 | False alarms on $100–249K jobs | Cost per 1,000 permits | Latency |
|---|---|---|---|---|---|---|
| SQL rules on permit fields | 75% | 53% | 0.62 | 31 / 100 | $0 | — |
| Keyword rules on text | 65% | 52% | 0.58 | 36 / 100 | $0 | — |
| `gpt-6-luna` (3 runs) | 84% | 61% | 0.69–0.71 | 24 / 100 | $0.06 | 1.0 s |
| `gpt-6.2-sol` (1 run) | 84% | 66% | 0.74 | 25 / 100 | $1.18 | 1.5 s |
| TypeSafe Jev 1.14, non-LLM classifier (3 runs) | 78% | 66% | 0.72 | 36 / 100 | $0.02 | 0.1 s |

- The small model beats the best free rule by **+0.09 F1** for about six cents per 1,000 permits. The large model adds 0.03 more at about **18×** the price.
- Jev ties the small model: the F1 gap is +0.01 with a 95% paired-bootstrap interval of −0.03 to +0.05. It costs about a quarter as much and is about nine times faster, but raises more false alarms.
- Every approach misses about a third of big jobs. Read by hand, most misses are expensive versions of ordinary-sounding work (a $315K bathroom gut, a $987K roof on a housing project). The scope text doesn't carry the price, so the next gain comes from adding the building itself (assessed value, units, size), not from a bigger model.

**F1** is one number from 0 to 1 that is high only when both precision (of the jobs it flagged, how many were big) and recall (of the big jobs, how many it caught) are high.

### Can public records spot a rebuild before anyone files? (backtest)

All **20,069** Falmouth residential parcels were scored on their **FY2022** assessor record with points written from Longfellow's own projects, before the test was run. The score was then checked against which homes later had a big-project Conservation Commission filing in **2025–26**.

| Ranking | AUC | Later big projects in the top 10% | Lift vs random |
|---|---|---|---|
| Longfellow profile score | 0.78 | **38 of 105** | **3.6×** |
| Assessed value only (one SQL sort) | 0.72 | 24 of 105 | 2.3× |
| Land share only | 0.80 | 24 of 105 | 2.3× |
| Picking at random | 0.50 | about 10.5 of 105 | 1.0× |

For teardowns and new homes only, the top 10% held **16 of 36** (4.4×). Computed by code, no model. The top 10% is 2,007 homes, and only about 2% of them filed, so this is a signal for where to look, not a list of clients.

### Does the filing triage agree with a person? (50 Falmouth filings)

I labeled 50 filings myself (fixed-seed sample across the three code buckets: 20 the word lists call big, 15 unclear, 15 noise) as big project, small project or not building. The labeling screen shows only the filing text, not what code or the model decided. Scored on big project vs everything else:

| Approach | Agrees with me | Big projects caught | False alarms |
|---|---|---|---|
| Word lists only (code) | 47 / 50 | 19 of 21 | 1 |
| `gpt-6-luna` reading each filing ("strong" fit = big) | 47 / 50 | 18 of 21 | **0** |

They tie on agreement but fail differently. The word lists catch more big jobs and raise one false alarm (a porch and deck addition I'd call small). The model never raised a false alarm but was more cautious: it missed two filings that add living space without the usual words ("construct two dormers", "demolish the garage and construct an addition in its place") and one house teardown that didn't mention a rebuild. That matches how the radar is built: the word lists decide the clear cases for free, and the model only reads what they can't settle. Fifty filings is a small sample, so read this as a sanity check, not a precision estimate.

### Can you trust what the agent writes?

**129** research briefs were written, one per lead, and **0** contained a number that the records the agent pulled did not contain. Each brief costs about $0.0003 and takes about 4 seconds.

### What it cost

All model spend for the whole project, every eval run included: **$0.85** over 4,139 logged calls (list prices). Running the radar itself (201 filing reads plus 129 briefs) cost about **$0.06**.

## How the scores work

**Lead score** (`src/wlq/score.py`, `src/wlq/triage.py`): a plain sum.

| Points | Reason |
|---|---|
| +15 / −30 | Inside / outside Longfellow's service area |
| +10 / +12 | Single-family home / buildable vacant land |
| +15 | Land is 60%+ of assessed value (the house is worth little next to the lot) |
| +10 | House built before 1980 |
| +10 | Sold in the last 3 years |
| +12 / +6 | Assessed at $1.5M+ / $800K+ |
| +8 | In a FEMA Special Flood Hazard Area (a rebuild must meet elevation rules) |
| +20 | Filed a teardown, rebuild or addition with the Conservation Commission |
| +25 / +10 | AI read it as a strong / possible fit |
| +10 / +5 | Last heard at a hearing within 6 / 12 months |

**Rebuild lookalike score** (`src/wlq/lookalike.py`): single-family home or buildable land +10; land 70%+ of value +20 (55–70% +10); land assessed $750K+ +15 ($400K+ +8); built 1960 or earlier +10 (1961–80 +5); house under 1,500 sq ft +10; sold in the 3 years before the assessment +10. The top 10% starts at 40 points.

**Filing filter** (`src/wlq/triage.py`): a filing is kept if it says raze, demolish, tear down, rebuild, new dwelling, addition or second story. It is dropped if it only mentions things like a dock, septic, planting, fence, shed, deck or wall with no house words. The AI reads everything else.

## Synthetic and edited data (please read)

- **`data/eval_cases.json` is synthetic.** It belongs to an earlier inbound-lead prototype (`/inbound`). Every name, email, message and click id in it is invented. Its labels were written by an AI model from a rubric before any approach ran, so its results are a smoke test, not proof. In this public copy the **house numbers were removed** from its addresses so no invented message points at a real home. Because of that, rerunning that one eval will not reproduce its stored results.
- **Map points in `data/lookalike_results.json` are rounded to about 100 m** (3 decimal places), so the density layer never marks a single home.
- **Filing descriptions are cut to their first sentence** at ingest, because applicant and trust names often follow it.
- Everything else in `data/` is computed output from real public records: the permit eval (`permit_eval_results.json`, with each permit's scope text as published by the City), the lookalike backtest, Boston ZIP boundaries and Longfellow's 13 published projects (`longfellow_projects.json`, recorded by hand with links; no client names or street numbers).
- The SQLite database, raw downloads and HTTP cache are not in the repo (`.gitignore`). The run steps below rebuild them.

## Data sources and licenses

| Source | Used for | License / terms |
|---|---|---|
| [Town of Falmouth Conservation Commission agendas](https://www.falmouthma.gov/AgendaCenter) | The filings | Posted public records, no license stated. Fetched at 1 request/second and cached; the PDFs are not republished, each lead links to the Town's PDF ([robots.txt](https://www.falmouthma.gov/robots.txt)) |
| [City of Boston Approved Building Permits](https://data.boston.gov/dataset/approved-building-permits) | Eval labels and the market map | [ODC Public Domain Dedication and License (PDDL)](https://opendatacommons.org/licenses/pddl/). The applicant column is dropped at ingest |
| [MassGIS Property Tax Parcels](https://www.mass.gov/info-details/massgis-data-property-tax-parcels) | Property records, lookalike score | Public domain; credit MassGIS (Bureau of Geographic Information), Commonwealth of Massachusetts EOTSS ([FAQ](https://www.mass.gov/info-details/massgis-frequently-asked-questions)). Owner fields are never requested |
| [FEMA National Flood Hazard Layer](https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer) | Flood zones | US federal data ([catalog](https://catalog.data.gov/dataset/national-flood-hazard-layer-nfhl)) |
| [US Census Bureau Geocoder](https://geocoding.geo.census.gov/geocoder/) | Address → location | US federal service ([terms](https://www.census.gov/data/developers/about/terms-of-service.html)) |
| [US Census Gazetteer, ZIP Code Tabulation Areas](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) and [TIGERweb ZCTA boundaries](https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer/1) | Boston ZIP points and shapes | US federal data ([terms](https://www.census.gov/data/developers/about/terms-of-service.html)) |
| [Longfellow Design Build project pages](https://www.longfellowdb.com/) | What Longfellow builds | The company's own public pages; 13 facts recorded by hand with URLs ([robots.txt](https://www.longfellowdb.com/robots.txt)) |
| [OpenFreeMap](https://openfreemap.org/) basemap | Map tiles | © OpenMapTiles, © OpenStreetMap contributors |

Every source is listed in a registry (`src/wlq/config.py`). Ingest refuses any source that has no recorded license, license link, robots status, personal-data class and allowed use.

Models: OpenAI `gpt-6-luna` and `gpt-6.2-sol` ([pricing](https://developers.openai.com/api/docs/pricing)), and TypeSafe Jev 1.14 ([pricing](https://docs.typesafe.ai/models)). The agent also has a Claude loop written to the same contract; it has not been run yet.

## Limits

- It's a prototype: no lead has been worked by a sales team, so nothing here is tied to meetings, contracts or revenue yet.
- The Falmouth triage has been checked against one person (me) on 50 filings, not against a sales team's idea of a good lead.
- Declared permit costs are self-reported and often low. The eval sample is balanced; real prevalence is 8% (1,198 of 14,462 permits), so precision in real use would be lower.
- Falmouth assessor data in MassGIS is FY2022. 11 leads are not on the map because the geocoder matched a different street.
- A filing means a project is planned, not that the owner is looking for a builder.

## Run it

Needs Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env                 # OPENAI_API_KEY and/or ANTHROPIC_API_KEY (only for the model steps)
uv run python -m wlq.falmouth        # Falmouth agendas, about 3 min at 1 request/s
uv run python -m wlq.boston          # Boston permits, last 24 months
uv run python -m wlq.triage          # build the radar (about $0.02)
uv run python -m wlq.permit_eval     # real-label eval (about $0.60 with both OpenAI models)
uv run python -m wlq.lookalike       # rebuild-lookalike backtest (no model)
uv run uvicorn wlq.app:app --port 8777 --app-dir src
uv run pytest -q
```

Open http://localhost:8777. `scripts/build_static.py` freezes the app into the read-only copy served on GitHub Pages.

## Layout

```
src/wlq/
  falmouth.py   agenda PDFs → filings          boston.py     City permit CSV
  triage.py     filter + AI read + ranking     score.py      lead score points
  agent.py      tool-calling research agent    pipeline.py   number check on AI text
  permit_eval.py  real-label eval              jev_arm.py    Jev classifier arm
  lookalike.py  parcel score + backtest        geo.py, enrich.py  parcel, flood, geocode lookups
  llm.py        structured calls + cost log    config.py     source registry and license gate
  app.py        FastAPI app                    static/       radar.html, map3d.js, index.html (/inbound)
tests/          13 tests
docs/DESIGN.md  the UI's design system
```

Built by Hemnaath Balasubramani, with AI coding assistants used for parts of the code and the UI.
