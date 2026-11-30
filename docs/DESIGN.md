---
name: Longfellow Early-Signal Radar
description: A working nautical chart of Longfellow's home water, printed in two inks, code and model.
colors:
  land: "#F2E2B3"
  land-deep: "#E8D49A"
  land-ink: "#3A3020"
  land-ink-soft: "#5E5236"
  water: "#FFFFFF"
  shoal: "#D3E8F3"
  shoal-pale: "#EAF4FA"
  chart-black: "#17191C"
  chart-black-2: "#454C55"
  chart-black-3: "#5F6670"
  hairline: "#C7D2DA"
  chart-magenta: "#A3206F"
  chart-magenta-2: "#C04A8E"
  magenta-wash: "#F8E8F1"
  danger-red: "#B3261E"
  danger-wash: "#FBEAE8"
  verified-green: "#2C6A37"
  map-water: "#CFE6F3"
  map-water-margin: "#E6F2F9"
  map-road: "#D8C58E"
  map-building: "#E3D3A2"
  beam-possible: "#C77AA8"
  night-land: "#2A2418"
  night-land-deep: "#383021"
  night-land-ink: "#EADFBF"
  night-land-ink-soft: "#C9BC98"
  night-water: "#0B151F"
  night-shoal: "#13283A"
  night-shoal-pale: "#0F1E2C"
  night-ink: "#DCE4EA"
  night-ink-2: "#AEBBC6"
  night-ink-3: "#93A2AF"
  night-hairline: "#243749"
  night-magenta: "#F28DC6"
  night-magenta-2: "#D873AE"
  night-magenta-wash: "#3A1631"
  night-red: "#FF9A90"
  night-red-wash: "#3B1714"
  night-green: "#93D3A0"
  night-neatline: "#6B6249"
  night-beam-possible: "#A8608C"
typography:
  figure:
    fontFamily: "Public Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 700
    letterSpacing: "-0.01em"
    fontFeature: "tnum"
  headline:
    fontFamily: "Public Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "19px"
    fontWeight: 700
    lineHeight: 1.25
  title:
    fontFamily: "Public Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 700
    letterSpacing: "-0.005em"
  body:
    fontFamily: "Public Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "tnum"
  label:
    fontFamily: "Public Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "11.5px"
    fontWeight: 600
  sounding:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "26px"
    fontWeight: 300
    lineHeight: 1
  sounding-large:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "38px"
    fontWeight: 300
    lineHeight: 1
  mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "11.5px"
rounded:
  none: "0px"
spacing:
  gutter: "clamp(16px, 2.4vw, 32px)"
  xs: "8px"
  sm: "12px"
  md: "14px"
  lg: "18px"
  xl: "24px"
  section: "22px"
components:
  rail:
    backgroundColor: "{colors.land}"
    textColor: "{colors.land-ink}"
    rounded: "{rounded.none}"
    height: "52px"
  tab:
    textColor: "{colors.land-ink-soft}"
    height: "44px"
    padding: "0 12px"
  tab-selected:
    textColor: "{colors.land-ink}"
  field:
    backgroundColor: "{colors.water}"
    textColor: "{colors.chart-black}"
    rounded: "{rounded.none}"
    height: "34px"
    padding: "0 10px"
  segmented:
    backgroundColor: "{colors.water}"
    textColor: "{colors.chart-black}"
    rounded: "{rounded.none}"
    height: "32px"
    padding: "0 11px"
  segmented-hover:
    backgroundColor: "{colors.shoal-pale}"
  segmented-pressed:
    backgroundColor: "{colors.chart-black}"
    textColor: "{colors.water}"
  queue-row-hover:
    backgroundColor: "{colors.shoal-pale}"
  queue-row-current:
    backgroundColor: "{colors.shoal}"
  pill-new:
    textColor: "{colors.chart-black-2}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "2px 7px"
  pill-watching:
    backgroundColor: "{colors.shoal-pale}"
    textColor: "{colors.chart-black}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "2px 7px"
  pill-pursue:
    backgroundColor: "{colors.chart-black}"
    textColor: "{colors.water}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "2px 7px"
  pill-not-a-fit:
    textColor: "{colors.chart-black-3}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "2px 7px"
  detail-sheet:
    backgroundColor: "{colors.water}"
    textColor: "{colors.chart-black}"
    rounded: "{rounded.none}"
    padding: "14px 18px 18px"
  detail-sheet-header:
    backgroundColor: "{colors.shoal-pale}"
    typography: "{typography.headline}"
    padding: "14px 18px 12px"
  tag-record:
    textColor: "{colors.chart-black}"
    rounded: "{rounded.none}"
    height: "24px"
    padding: "0 8px"
  tag-model:
    textColor: "{colors.chart-magenta}"
    rounded: "{rounded.none}"
    height: "24px"
    padding: "0 8px"
  source-chip:
    textColor: "{colors.chart-black-3}"
    rounded: "{rounded.none}"
    padding: "0 5px"
  model-read:
    backgroundColor: "{colors.magenta-wash}"
    textColor: "{colors.chart-magenta}"
    rounded: "{rounded.none}"
    padding: "8px 10px"
  button-primary:
    backgroundColor: "{colors.chart-black}"
    textColor: "{colors.water}"
    rounded: "{rounded.none}"
    height: "34px"
    padding: "0 12px"
  button-primary-hover:
    backgroundColor: "{colors.chart-black-2}"
  button-secondary:
    backgroundColor: "{colors.water}"
    textColor: "{colors.chart-black}"
    rounded: "{rounded.none}"
    height: "34px"
    padding: "0 12px"
  button-secondary-hover:
    backgroundColor: "{colors.shoal-pale}"
  layer-panel-header:
    backgroundColor: "{colors.shoal-pale}"
    typography: "{typography.label}"
    padding: "8px 12px"
  layer-row:
    textColor: "{colors.chart-black}"
    padding: "9px 12px"
  map-caption:
    backgroundColor: "{colors.land}"
    textColor: "{colors.land-ink}"
    rounded: "{rounded.none}"
    padding: "9px 12px"
  totals-figure:
    textColor: "{colors.chart-black}"
    typography: "{typography.figure}"
---

# Design System: Longfellow Early-Signal Radar

## Overview

**Creative North Star: "The Chart of Buzzards Bay"**

The radar is a working NOAA-style nautical chart, worked as an operator tool rather than a dashboard. Buff land holds one compact header rail; white work water holds a full-width work surface; thin dotted rules, a graduated neatline under the rail, and a double neatline round the map do the structural work that cards and shadows do elsewhere. Provenance is the organising idea: every figure is printed in one of two inks, and the legend for them sits in the rail on every tab.

Density is that of a working chart in Operate mode: a lead queue on the left, the selected lead's detail sheet on the right, tabular numerals, hairline and dotted rules, sharp corners, no fills except the land tint, the shoal tints for selection and sheet headers, and the magenta wash for model text. Scores are set as soundings, in light serif italic, the way depths are printed on a chart. The tool shows results and lets the rep act; the narrative lives outside the tool. Dark mode is a night chart (dark land, deep water, pink overprint), not an inverted page.

**Key Characteristics:**
- Two inks carry meaning: chart black for code over public records, chart magenta for model output.
- Buff land rail, one line tall, closed by a graduated neatline; white water body edge to edge.
- Square corners everywhere; rules, not boxes or shadows, separate content.
- Scores as italic serif soundings; all other type in Public Sans with tabular numerals.
- Work surfaces are queue plus detail: filter, pick, read, act.
- The 3D map basemap is repainted in the same chart palette, beams in magenta, code-counted layers in a shoal-to-ink depth ramp.

## Colors

A nautical chart palette: buff land, white and shoal-blue water, black ink, magenta overprint, with a separate night chart set.

### Primary
- **Chart Black** (chart-black): every computed figure, body text, section and column-head rules, the primary button and the Pursue pill. It means "counted by code from a public record."
- **Chart Magenta** (chart-magenta): every model-written or model-judged thing: the model legs of the pipeline strip, the model scope in each queue row, model tags, the model-read box, model points in the score breakdown, research briefs, the next-step callout, the model layer in the map panel, map beams, model rows and model totals, plus the focus ring and caret. Chart Magenta 2 (chart-magenta-2) is declared in both themes but no current component uses it.
- **Magenta Wash** (magenta-wash): background behind model prose blocks and the text-selection wash, always with magenta text when it holds prose.

### Neutral
- **Buff Land** (land) and **Deep Buff** (land-deep): header rail, map caption, office labels; deep buff is the rail button hover.
- **Land Ink** (land-ink) and **Soft Land Ink** (land-ink-soft): text and rules on buff; soft for unselected tabs, tab counts and the "Data through" scope.
- **Work Water** (water): page, sheet, field and secondary button fill.
- **Shoal Blue** (shoal): the current queue row and the winning table row; also the map ground. **Pale Shoal** (shoal-pale): hover on rows, buttons and segments; the detail sheet header and layer panel header tint; the Watching pill; skeletons.
- **Ink 2 / Ink 3** (chart-black-2, chart-black-3): secondary text, column heads, dotted rules, field borders; **Hairline** (hairline) for source chips and the New pill border.

### Status
- **Danger Red** (danger-red, danger-wash): upcoming hearings ("Next" dates), negative score points, warnings, risk tags, and checks that still need work. **Verified Green** (verified-green): verified or measured states only (the brief's number-check line, a measured scorecard row).

### Night chart
Every token above has a night counterpart (night-*), switched by `prefers-color-scheme: dark` unless `data-theme="light"`, and forced by `data-theme="dark"`. The night neatline uses its own muted buff (night-neatline) instead of the ink.

### Map palette
`map3d.js` repaints the MapLibre basemap per theme: land and land-2 as the rail buffs, water map-water with map-water-margin, roads map-road, buildings map-building, labels land-ink with a land halo. Strong-fit beams and the sweep use chart-magenta (night-magenta at night); possible-fit beams use beam-possible. Code-counted layers (rebuild-lookalike density, Boston ZIP extrusions) use a depth ramp from pale shoal blue through a mid sounding blue to chart black (inverted at night), like contoured depth tints; it is a map-only scale, not a UI colour.

### Named Rules
**The Two Inks Rule.** Chart black means computed by code from public records; chart magenta means written or judged by a model. Magenta never decorates, and nothing a model produced is ever printed in black.

**The Legend Always Rule.** Any surface that uses both inks carries the key ("Public records, computed by code" / "Written or judged by a model") within view; the rail carries it globally at every width, and the map's layer panel names each layer's ink locally.

## Typography

**Body Font:** Public Sans (with ui-sans-serif, system-ui)
**Sounding Font:** Source Serif 4, light italic, optical size 8..60 (with Georgia)
**Mono:** ui-monospace, for agent trace keys only

**Character:** A US government sans for the chart's printed notes, and a light italic serif for numbers that behave like depth soundings.

### Hierarchy
- **Figure** (700, 20px, -0.01em, tabular): totals rows on Spend and Market. Pipeline strip values are the same voice at 15px.
- **Headline** (700, 19px, 1.25): the selected lead's address in the detail sheet header.
- **Title** (700, 15px): section headings (h2); h3 is 14px. The rail name is 16px 700.
- **Body** (400, 14px, 1.5, tabular numerals): running text. Filing text 14.5px at 68ch; ledes 13px in ink-2; verdicts 14px at 95ch; queue addresses 600 14px.
- **Label** (600, 11.5px): column heads, block labels over a 1.5px rule, status pills. Tags 12px, metadata 12.5px, source chips 10.5px, tab and segment labels 13 to 13.5px. Sentence case, no tracking.
- **Sounding** (Source Serif 4 300 italic, 26px queue / 38px sheet header, line-height 1): fit scores, right-aligned in a 48px column; ink-2 at rest, ink when current.

### Named Rules
**The Soundings Rule.** Only scores are set in the serif italic. Counts, costs and dates stay in Public Sans tabular numerals.

**The One-Sentence Lede Rule.** This is an Operate tool: a section lede is one sentence at most, and narrative, method and caveats live in a folded details block, never in running prose on the surface.

## Layout

Full-width work surface with a fluid gutter (clamp 16px to 32px); main pads 18px on top. The Leads tab stacks a pipeline strip, a toolbar, then the work grid: lead queue (1.1fr) and detail sheet (1fr), 24px apart. The queue scrolls inside itself (viewport height minus 252px, min 360px) under a fixed column head; the sheet is sticky under the rail (top 76px) and scrolls internally. The Market tab is the map (fills the viewport minus 150px, min 520px) beside a 340px side panel, 20px apart. Sections below the first open on a 1.5px ink rule with 22px above. Paired tables use a two-column grid with 24px gaps.

At 1240px the "Data through" scope hides. At 1060px and below every split goes to one column, the sheet stops being sticky, the queue caps at 62vh and the map at 560px. At 760px the rail stops sticking; tabs take their own scrolling line and the ink legend its own line below; the column head hides and queue rows reflow to sounding, address and pill on one line with the date below; the search field goes full width; the map is 460px.

## Elevation & Depth

Flat. Depth on this chart is printed, not lifted: tint (land vs water vs shoal), rule weight (1.5px solid ink for structure, 1px solid for frames, 1px dotted for row separators), and the neatlines. The one soft shadow is the MapLibre popup (`0 4px 14px rgb(0 0 0 / .18)`), which floats over the 3D scene; the map frame's `box-shadow: 0 0 0 5.5px` is an outer neatline ring, not elevation.

### Named Rules
**The Printed Depth Rule.** Separate things with tint and rules. No card shadows, no raised panels.

## Shapes

Square corners throughout (0px), including fields, selects (chevron drawn with two gradients), MapLibre controls and popups, which are overridden to match. Recurring geometry is chart furniture: the graduated neatline (alternating 24px ink and land segments between two ink rules), the double map neatline (1.5px ink, 4px water gap, ink ring), the compass rose mark, small drawn course arrows (28 by 10) in the pipeline strip, and the office marker as an 11px 45-degree ink diamond with a water outline. Icons are inline 24px-grid line SVGs at 16px, 1.7 stroke, round caps.

## Components

### Rail
One compact buff line (min 52px): 30px compass rose, the name (700 16px) and a "Data through" scope set off by a soft land-ink rule, the tabs inline, the two-ink legend (10px squares, 12px), and a 32px square theme button (soft land-ink border, deep buff hover). It closes with the graduated neatline. Sticky above 760px.

### Tabs
Text tabs inline on the rail, 44px tall, 600 13.5px soft land ink, with an optional count in 500 12px; hover and selected go full land ink, and selected gets a 3px land ink bar inset 12px. Proper tablist with roving tabindex and arrow keys.

### Pipeline Strip
The funnel as one course line above the toolbar: legs (15px 700 ink value plus a 13px ink-2 label) joined by small drawn arrows in ink-3, closed by a dotted ink-3 rule. Legs the model performs are magenta, value and label. A right-aligned extra leg holds the count of hearings ahead. No box, no animation.

### Toolbar
A wrapping row of square controls 8 to 10px apart: a 240px search field, the fit segmented filter, village and status selects, a "Hearing ahead" check, a sort select, a live count ("n of m leads", 13px ink-2, pushed right), and an Export CSV secondary button with a download icon. Fields are 34px, 1px ink-3 border (ink on hover), water fill, 13.5px; checks are 16px with ink accent.

### Segmented Control
1px ink frame, water buttons separated by ink rules, 32px min height, 600 13px; hover pale shoal; pressed fills ink with water text; disabled at 55% opacity. Used for fit filters, lead status, map view and labeling.

### Lead Queue
A column head (11.5px 600 ink-2 over a 1.5px ink rule) over rows on a four-column grid: 48px sounding, property and project, 150px hearing, 84px status. The middle cell is the address (600 14px, ellipsis) over a 12.5px line with the model's scope in magenta and the filing description in ink-2. Hearing dates are ink-2; an upcoming one reads "Next" plus the date in red 600. Rows divide with dotted ink-3 rules, take pale shoal on hover and shoal when current; arrow keys move the selection. A Not-a-fit row dims its address and sounding to ink-3. The empty state is a bold line plus one sentence on how to clear it.

### Status Pill
The rep's own triage label, 11.5px 600, 2px 7px, square, 1px border. New: hairline border, ink-2. Watching: ink-3 border on pale shoal, ink text. Pursue: ink fill, water text. Not a fit: ink-3 with a line-through. All black-ink states, since the rep sets them, not a model.

### Detail Sheet
1px ink frame on water, sticky beside the queue. The header is tinted pale shoal over a 1px ink rule: address as headline, a 38px sounding spanning two rows, and a 13px where-line (village, next or last hearing, hearing count). The body (14px 18px 18px, 14px gaps) runs: status segmented control, filing text, tags, the model-read box, any warning, the agent box, then the property record and score breakdown.

### Agent Box
Opens on a 1.5px ink rule: a primary "Run research agent" button (plus a secondary re-run), a one-line 12.5px hint, then the brief in magenta, a magenta next-step callout, the green or red number-check line, a 12px ink-3 usage line, and a folded agent trace with mono keys.

### Property Record and Source Chips
A block label (11.5px 600 ink-2 over a 1.5px ink rule) above a facts table: 13px, dotted rules, label in ink-2, value 600 right-aligned, source chip last. Source chips are 10.5px 600 ink-3 with a hairline border, the license trail for every fact.

### Score Breakdown
"Why it scores n": a points list on a 34px / 1fr grid with dotted rules, points bold and right-aligned (negative in red). The point that comes from the model read prints in magenta.

### Tags
24px, 1px border, 600 12px, square; ink for records, magenta for model judgements, red for risk. A tag may be a link (agenda PDF) with a 13px external icon.

### Model Read and Next Step
Magenta 1px border on magenta wash, magenta text, 8px 10px padding, 13.5px, opening with a bold "Model read" and its cost. The next-step callout is the same treatment at 600 weight with an arrow icon. Warnings reuse the shape in red.

### Buttons
Square, 34px min, 1px ink border, 600 13.5px, icon and label 7px apart. Secondary (default) is water with ink text (hover pale shoal); primary is ink with water text (hover ink-2). Disabled at 55% opacity with a progress cursor. Focus everywhere is a 2px magenta outline, 2px offset.

### Data Tables
11.5px 600 ink-2 headers over a 1.5px ink rule, 13.5px cells padded 8px 10px and divided by dotted ink-3 rules, numeric columns right-aligned. Model rows print their first cell magenta; the winning row takes shoal. Tables scroll sideways inside their own wrapper.

### Quality Scorecard and Checks
The Quality tab leads with a scorecard table (check, tested on, result, status), each check linking to its section. Status is a 600 icon-plus-word mark: green "Measured" or red "Needs labels". Each check section then shows its table, one verdict line (14px, 95ch, model names in magenta), and a closed "Method" details block holding labels, caveats and misses in 13px ink-2.

### Totals Row
A wrapping row of figures 28px apart: 20px 700 value over a 13px ink-2 label. Model-spend figures print magenta. Used on Spend and in the Market side panel.

### Map Frame and Layer Panel
The map fills its column inside the double neatline on a shoal ground. Overlays are square and ink-framed: view segments and a primary Play tour button top-left; a buff caption bottom-left that fades and rises in (0.25s). There is no floating legend: the 340px side panel opens with a Layers list (1px ink frame, pale shoal header) where each row is a checkbox, a swatch (4 by 16 beam, or an 18 by 12 ramp chip), a 600 name and a one-line 12.5px ink-2 description; the model layer's name is magenta. Totals and village and ZIP tables follow. Office markers: ink diamond plus a buff label with a 12px bold name.

## Do's and Don'ts

### Do:
- **Do** print every model-produced word, score judgement or beam in chart magenta, and every counted figure in chart black.
- **Do** keep the two-ink legend in view on every surface that mixes them.
- **Do** separate content with 1.5px ink section rules and 1px dotted row rules.
- **Do** set scores as Source Serif 4 300 italic soundings, right-aligned.
- **Do** carry a source chip next to every fact drawn from a record.
- **Do** keep ledes to one sentence and fold method and caveats into a closed details block; the story belongs outside the tool.
- **Do** put map keys in the side panel's layer list, one line per layer, not in a floating legend over the map.
- **Do** use the night chart tokens for dark mode, including the muted night neatline.

### Don't:
- **Don't** use magenta for emphasis, decoration or brand accents; it is reserved for model output plus the focus ring, caret and selection wash.
- **Don't** round corners or add card shadows; this is a printed chart.
- **Don't** set counts, costs or dates in the serif italic.
- **Don't** introduce a third ink or a status colour beyond danger red and verified green.
- **Don't** write explanatory paragraphs on an Operate surface; a section gets one lede sentence and one verdict line.
