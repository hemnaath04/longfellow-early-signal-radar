// 3D market map: MapLibre GL (vector basemap + building extrusions) with a three.js layer drawn in the same camera.
// Falmouth filings are three.js beams (height = rank score). Boston ZIPs are their real Census boundaries,
// extruded by MapLibre (height = count of $250K+ permits, 15 m per permit).
// Agent-written vanilla JS. Pinned versions, loaded as ES modules from unpkg.
import * as maplibregl from "https://unpkg.com/maplibre-gl@6.17.0/dist/maplibre-gl.mjs";
import * as THREE from "https://unpkg.com/three@0.187.0/build/three.module.js";

const CSS = "https://unpkg.com/maplibre-gl@6.17.0/dist/maplibre-gl.css";
const STYLES = { dark: "https://tiles.openfreemap.org/styles/positron", light: "https://tiles.openfreemap.org/styles/positron" };
// Longfellow's own public office addresses (longfellowdb.com/locations), geocoded with the US Census geocoder.
const HQ = [-71.080914, 42.341398];        // 549 Columbus Ave, Boston (South End)
const FAL_OFFICE = [-70.600948, 41.554690]; // 850 Main St, Falmouth
// Chart inks: magenta = judged by a model (filing beams, sweep), black = counted by code (Boston columns).
const PAL = {
  dark:  { strong: 0xf28dc6, possible: 0xa8608c, sweep: 0xf28dc6, zipLo: "#1d3a52", zipMid: "#6f98b8", zipHi: "#e6edf2", zipHover: "#eadfbf", zipLine: "#93a2af", bld: "#3a3324",
           land: "#2a2418", land2: "#332c1d", water: "#13283a", water2: "#0f1e2c", road: "#4a4232", text: "#c9bc98", halo: "#0b151f" },
  light: { strong: 0xa3206f, possible: 0xc77aa8, sweep: 0xa3206f, zipLo: "#cfe3ef", zipMid: "#4f7595", zipHi: "#17191c", zipHover: "#e8d49a", zipLine: "#17191c", bld: "#e3d3a2",
           land: "#f2e2b3", land2: "#ead79f", water: "#cfe6f3", water2: "#e6f2f9", road: "#d8c58e", text: "#3a3020", halo: "#f2e2b3" },
};
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };
const ease = t => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);
const TAU = Math.PI * 2;
// Raw ShaderMaterials output colors as given, so keep hex colors in sRGB (no linear conversion).
THREE.ColorManagement.enabled = false;

export function init(el, data, { onPick, caption }) {
  if (!document.querySelector(`link[href="${CSS}"]`)) document.head.insertAdjacentHTML("beforeend", `<link rel="stylesheet" href="${CSS}">`);
  const pts = data.falmouth.points, zips = data.boston.by_zip, shapes = data.boston.shapes, look = data.lookalike || [];
  const M_PER_PERMIT = 15;
  const lons = pts.map(p => p.lon), lats = pts.map(p => p.lat);
  const FAL = [(Math.min(...lons) + Math.max(...lons)) / 2, (Math.min(...lats) + Math.max(...lats)) / 2];

  const map = new maplibregl.Map({
    container: el, style: STYLES[isDark() ? "dark" : "light"], center: FAL, zoom: 11.2, pitch: 58, bearing: -18,
    maxPitch: 78, cooperativeGestures: true, canvasContextAttributes: { antialias: true }, attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");

  // ---- three.js scene, in meters around a local origin (x east, y north, z up) ----
  const origin = maplibregl.MercatorCoordinate.fromLngLat(FAL, 0);
  const unit = origin.meterInMercatorCoordinateUnits();
  const local = (lng, lat) => { const m = maplibregl.MercatorCoordinate.fromLngLat([lng, lat], 0); return [(m.x - origin.x) / unit, -(m.y - origin.y) / unit]; };
  const base = new THREE.Matrix4().makeTranslation(origin.x, origin.y, origin.z).scale(new THREE.Vector3(unit, -unit, unit));
  let mvp = new THREE.Matrix4();

  const scene = new THREE.Scene(), camera = new THREE.Camera();
  const beams = [], rings = [];
  const pal = () => PAL[isDark() ? "dark" : "light"];

  const beamVS = `varying float vH; void main(){ vH = position.z; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`;
  const beamFS = `uniform vec3 uColor; uniform float uGlow; uniform float uAlpha; uniform float uK; varying float vH;
    void main(){ float fade = pow(1.0 - vH, 1.3); vec3 c = mix(uColor, vec3(1.0), uGlow * 0.55);
      gl_FragColor = vec4(c, clamp(fade * (uAlpha + uGlow * 0.85), 0.0, 1.0) * uK); }`;
  // Street-level zooms: thin out the data layers so buildings and offices stay readable.
  const beamK = { value: 1 };
  const unitBeam = (r) => { const g = new THREE.CylinderGeometry(r, r, 1, 20, 1, true); g.rotateX(Math.PI / 2); g.translate(0, 0, 0.5); return g; };
  const gOuter = unitBeam(1), gCore = unitBeam(1), gRing = new THREE.RingGeometry(0.82, 1, 64);

  const maxD = Math.max(...pts.map(p => Math.hypot(...local(p.lon, p.lat))));
  pts.forEach(p => {
    const [x, y] = local(p.lon, p.lat);
    const h = 260 + (p.score - 33) / 86 * 1640;
    const u = { uColor: { value: new THREE.Color() }, uGlow: { value: 0 }, uAlpha: { value: 0.2 }, uK: beamK };
    const uc = { uColor: u.uColor, uGlow: u.uGlow, uAlpha: { value: 0.85 }, uK: beamK };
    const mk = (geo, uni, r) => { const m = new THREE.Mesh(geo, new THREE.ShaderMaterial({ uniforms: uni, vertexShader: beamVS, fragmentShader: beamFS, transparent: true, depthWrite: false, side: THREE.DoubleSide }));
      m.scale.set(r, r, 1); m.frustumCulled = false; return m; };
    const g = new THREE.Group(); g.position.set(x, y, 0); g.scale.z = 0.0001;
    g.add(mk(gOuter, u, p.fit === "strong" ? 85 : 60), mk(gCore, uc, p.fit === "strong" ? 20 : 14));
    g.children.forEach(c => c.scale.z = h);
    scene.add(g);
    const dist = Math.hypot(x, y);
    beams.push({ p, g, u, h, x, y, ang: Math.atan2(y, x), delay: 250 + dist / maxD * 1300 });
    if (p.fit === "strong") {
      const rm = new THREE.Mesh(gRing, new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide }));
      rm.position.set(x, y, 3); rm.frustumCulled = false; scene.add(rm);
      rings.push({ m: rm, phase: Math.random() });
    }
  });

  // Radar sweep disc centred on the Falmouth cluster.
  const R = maxD + 900;
  const sweepU = { uAngle: { value: 0 }, uColor: { value: new THREE.Color() }, uR: { value: R }, uK: { value: 1 } };
  const sweep = new THREE.Mesh(new THREE.CircleGeometry(R, 160), new THREE.ShaderMaterial({
    uniforms: sweepU, transparent: true, depthWrite: false, side: THREE.DoubleSide,
    vertexShader: `varying vec2 vP; void main(){ vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
    fragmentShader: `uniform float uAngle; uniform vec3 uColor; uniform float uR; uniform float uK; varying vec2 vP;
      void main(){ float r = length(vP); float a = atan(vP.y, vP.x);
        float d = mod(a - uAngle, 6.2831853);
        float trail = exp(-d * 2.6) * 0.42 + smoothstep(0.018, 0.0, d) * 0.55;
        float m = mod(r, uR / 4.0); float grid = smoothstep(16.0, 0.0, min(m, uR / 4.0 - m)) * 0.12;
        float edge = smoothstep(uR, uR - 40.0, r) * smoothstep(uR - 90.0, uR - 40.0, r) * 0.5;
        // Compass-rose graduations: a tick every 5 degrees, longer every 30, like a chart's rose.
        float seg = (a + 3.14159265) / 6.2831853 * 72.0; float f = abs(fract(seg + 0.5) - 0.5);
        float major = step(0.5, 1.0 - step(0.5, mod(floor(seg + 0.5), 6.0)));
        float tlen = mix(110.0, 300.0, major);
        float tick = step(f, 0.06) * step(uR - 60.0 - tlen, r) * step(r, uR - 60.0) * 0.55;
        float a2 = (trail * 0.8 + grid + edge + tick) * smoothstep(uR, uR * 0.985, r) * uK;
        gl_FragColor = vec4(uColor, a2); }`,
  }));
  sweep.frustumCulled = false; sweep.position.z = 1; scene.add(sweep);

  // Boston ZIPs: real ZCTA boundaries extruded by MapLibre. Height is linear in permit count; colour ramps with it.
  const maxN = Math.max(...zips.map(z => z.n));
  let zipRise = 0, hoverZip = null;
  const zipHeight = k => ["*", ["get", "n"], M_PER_PERMIT,
    ["max", 0, ["min", 1, ["-", ["*", k, 1.6], ["*", ["-", 1, ["/", ["get", "n"], maxN]], 0.6]]]]];

  function paint() {
    const P = pal();
    beams.forEach(b => b.u.uColor.value.setHex(b.p.fit === "strong" ? P.strong : P.possible));
    const blend = isDark() ? THREE.AdditiveBlending : THREE.NormalBlending;
    scene.traverse(o => { if (o.material) { o.material.blending = blend; o.material.needsUpdate = true; } });
    rings.forEach(r => r.m.material.color.setHex(P.strong));
    sweepU.uColor.value.setHex(P.sweep);
    if (map.getLayer("wlq-zip-fill")) {
      map.setPaintProperty("wlq-zip-fill", "fill-extrusion-color", zipColor());
      map.setPaintProperty("wlq-zip-line", "line-color", P.zipLine);
      map.setPaintProperty("wlq-zip-label", "text-color", P.text); map.setPaintProperty("wlq-zip-label", "text-halo-color", P.halo);
    }
  }
  function zipColor() { const P = pal();
    return ["case", ["boolean", ["feature-state", "hover"], false], P.zipHover,
      ["interpolate", ["linear"], ["get", "n"], 1, P.zipLo, maxN * 0.4, P.zipMid, maxN, P.zipHi]]; }
  paint();

  // ---- animation clock ----
  let t0 = null, last = performance.now(), hover = null;
  const visible = () => el.offsetParent !== null && !document.hidden;
  function tick(now) {
    const rm = reduced();
    if (t0 === null) t0 = now;
    const t = rm ? 1e9 : now - t0, dt = Math.min(now - last, 50); last = now;
    if (!rm) sweepU.uAngle.value = (sweepU.uAngle.value - dt * 0.0009 + TAU) % TAU; else sweepU.uAngle.value = 1.1;
    const sa = sweepU.uAngle.value, zm = map.getZoom();
    beamK.value = Math.min(Math.max((15.2 - zm) / 1.6, 0.22), 1);
    sweepU.uK.value = (isDark() ? 1 : 0.7) * Math.min(Math.max((13.6 - zm) / 1.6, 0), 1);
    beams.forEach(b => {
      b.g.scale.z = Math.max(ease((t - b.delay) / 1100), 0.0001);
      const d = ((b.ang - sa) % TAU + TAU) % TAU;
      b.u.uGlow.value = b === hover ? 1 : (rm ? 0.15 : Math.exp(-d * 5) * 0.95);
    });
    rings.forEach(r => {
      const k = rm ? 0.5 : ((now / 2600 + r.phase) % 1);
      r.m.scale.setScalar(70 + k * 380); r.m.material.opacity = (1 - k) * (isDark() ? 0.7 : 0.5) * beamK.value;
    });
    const k = Math.min(Math.max((t - 200) / 1500, 0), 1);
    if (k !== zipRise && map.getLayer("wlq-zip-fill")) { zipRise = k; map.setPaintProperty("wlq-zip-fill", "fill-extrusion-height", zipHeight(ease(k))); }
  }

  const layer = {
    id: "wlq-three", type: "custom", renderingMode: "3d",
    onAdd(_m, gl) {
      if (!this.renderer) { this.renderer = new THREE.WebGLRenderer({ canvas: map.getCanvas(), context: gl, antialias: true }); this.renderer.autoClear = false; }
    },
    render(_gl, args) {
      tick(performance.now());
      mvp = new THREE.Matrix4().fromArray(args.defaultProjectionData.mainMatrix).multiply(base);
      camera.projectionMatrix = mvp;
      this.renderer.resetState();
      this.renderer.render(scene, camera);
      if (!reduced() && visible()) map.triggerRepaint();
    },
  };

  // Repaint the vector basemap in chart colours: buff land, tinted water, quiet roads, land-ink labels.
  function chartBasemap() {
    const P = pal();
    for (const l of map.getStyle().layers) {
      const id = l.id, set = (k, v) => { try { map.setPaintProperty(id, k, v); } catch {} };
      if (l.type === "background") set("background-color", P.land);
      else if (l.type === "fill" && /water/.test(id)) set("fill-color", P.water);
      else if (l.type === "fill" && /aeroway/.test(id)) set("fill-color", P.land2);
      else if (l.type === "fill" && /landcover|landuse|park|wood|grass|sand|ice/.test(id)) { set("fill-color", P.land2); set("fill-opacity", 0.35); }
      else if (l.type === "line" && /water|river|stream|canal/.test(id)) set("line-color", P.water);
      else if (l.type === "line" && /aeroway|runway|taxiway/.test(id)) set("line-color", P.land2);
      else if (l.type === "line" && /road|street|highway|bridge|tunnel|path|rail/.test(id)) set("line-color", P.road);
      else if (l.type === "line" && /boundary/.test(id)) set("line-color", P.road);
      else if (l.type === "symbol") { set("text-color", P.text); set("text-halo-color", P.halo); }
    }
  }
  function addLayers() {
    const P = pal();
    chartBasemap();
    if (map.getLayer("building")) map.setLayoutProperty("building", "visibility", "none");
    const firstSymbol = map.getStyle().layers.find(l => l.type === "symbol")?.id;
    if (!map.getLayer("wlq-3d-buildings")) map.addLayer({
      id: "wlq-3d-buildings", type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 13,
      paint: { "fill-extrusion-color": P.bld, "fill-extrusion-opacity": 0.85,
        "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 13, 0, 14, ["coalesce", ["get", "render_height"], 6]],
        "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0] },
    }, firstSymbol);
    if (!map.getSource("wlq-zips")) map.addSource("wlq-zips", { type: "geojson", data: shapes, promoteId: "zip" });
    if (!map.getLayer("wlq-zip-line")) map.addLayer({ id: "wlq-zip-line", type: "line", source: "wlq-zips",
      paint: { "line-color": P.zipLine, "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.4, 13, 1.2], "line-opacity": 0.7 } }, firstSymbol);
    zipRise = -1;
    if (!map.getLayer("wlq-zip-fill")) map.addLayer({ id: "wlq-zip-fill", type: "fill-extrusion", source: "wlq-zips",
      paint: { "fill-extrusion-color": zipColor(), "fill-extrusion-height": zipHeight(reduced() ? 1 : 0), "fill-extrusion-base": 0,
        "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], 12.5, 0.82, 14.5, 0.15], "fill-extrusion-vertical-gradient": true } });
    if (!map.getSource("wlq-zip-pts")) map.addSource("wlq-zip-pts", { type: "geojson", data: { type: "FeatureCollection",
      features: zips.map(z => ({ type: "Feature", geometry: { type: "Point", coordinates: [z.lon, z.lat] }, properties: { zip: z.zip, n: z.n } })) } });
    if (!map.getLayer("wlq-zip-label")) map.addLayer({ id: "wlq-zip-label", type: "symbol", source: "wlq-zip-pts", minzoom: 10.5,
      layout: { "text-field": ["format", ["get", "zip"], { "font-scale": 1 }, "\n", {}, ["concat", ["to-string", ["get", "n"]], " permits"], { "font-scale": 0.8 }],
        "text-font": ["Noto Sans Bold"], "text-size": 12, "text-allow-overlap": false },
      paint: { "text-color": P.text, "text-halo-color": P.halo, "text-halo-width": 1.6 } });
    // Rebuild lookalikes: density of the top 10% Falmouth parcels by the Longfellow profile score (no addresses).
    if (look.length && !map.getSource("wlq-look")) map.addSource("wlq-look", { type: "geojson", data: { type: "FeatureCollection",
      features: look.map(([lon, lat]) => ({ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: {} })) } });
    if (look.length && !map.getLayer("wlq-look-heat")) map.addLayer({ id: "wlq-look-heat", type: "heatmap", source: "wlq-look", maxzoom: 15.5,
      paint: { "heatmap-weight": 1, "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 9, 0.5, 13, 1.4],
        "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 9, 5, 12, 14, 15, 30],
        "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.2, P.zipLo, 0.55, P.zipMid, 1, P.zipHi],
        "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], 13, 0.7, 15.5, 0] } }, "wlq-zip-line");
    if (!map.getLayer("wlq-three")) map.addLayer(layer);
  }
  map.on("style.load", addLayers);
  // Start with the attribution collapsed so it does not cover the chart on small screens.
  map.once("load", () => el.querySelector(".maplibregl-ctrl-attrib.maplibregl-compact-show")?.classList.toggle("maplibregl-compact-show", false));

  // Re-theme when the page theme changes.
  let themeNow = isDark();
  const retheme = () => { if (isDark() === themeNow) return; themeNow = isDark(); paint(); chartBasemap();
    if (map.getLayer("wlq-3d-buildings")) map.setPaintProperty("wlq-3d-buildings", "fill-extrusion-color", pal().bld); map.triggerRepaint(); };
  new MutationObserver(retheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", retheme);

  // ---- office markers ----
  const office = (ll, title, sub) => { const d = document.createElement("div"); d.className = "office";
    d.innerHTML = `<i></i><span><b>${title}</b>${sub}</span>`; new maplibregl.Marker({ element: d, anchor: "left" }).setLngLat(ll).addTo(map); };
  office(HQ, "Longfellow HQ", "549 Columbus Ave, South End");
  office(FAL_OFFICE, "Longfellow Falmouth", "850 Main St");

  // ---- picking: distance from the cursor to each beam/column drawn as a screen-space segment ----
  const toScreen = (x, y, z) => { const v = new THREE.Vector4(x, y, z, 1).applyMatrix4(mvp); const c = map.getCanvas();
    return [(v.x / v.w + 1) / 2 * c.clientWidth, (1 - v.y / v.w) / 2 * c.clientHeight, v.w]; };
  const segDist = (px, py, a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], L = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((px - a[0]) * dx + (py - a[1]) * dy) / L)); return Math.hypot(px - a[0] - t * dx, py - a[1] - t * dy); };
  function pick(pt) {
    let best = null, bd = 14;
    for (const b of beams) { const a = toScreen(b.x, b.y, 0), c = toScreen(b.x, b.y, b.h * b.g.scale.z); if (a[2] <= 0) continue;
      const d = segDist(pt.x, pt.y, a, c); if (d < bd) { bd = d; best = { kind: "beam", o: b }; } }
    if (!best && map.getLayer("wlq-zip-fill")) {
      const f = map.queryRenderedFeatures([pt.x, pt.y], { layers: ["wlq-zip-fill"] })[0];
      if (f) best = { kind: "zip", o: { z: f.properties } };
    }
    return best;
  }
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "wlq-pop" });
  const human = s => String(s ?? "").replace(/_/g, " ");
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  map.on("mousemove", e => {
    const hit = pick(e.point);
    hover = hit?.kind === "beam" ? hit.o : null;
    const hz = hit?.kind === "zip" ? hit.o.z.zip : null;
    if (hz !== hoverZip) {
      if (hoverZip) map.setFeatureState({ source: "wlq-zips", id: hoverZip }, { hover: false });
      if (hz) map.setFeatureState({ source: "wlq-zips", id: hz }, { hover: true });
      hoverZip = hz;
    }
    map.getCanvas().style.cursor = hit?.kind === "beam" ? "pointer" : "";
    if (!hit) { popup.remove(); map.triggerRepaint(); return; }
    const html = hit.kind === "beam"
      ? `<b>${hit.o.p.score} pts · ${esc(human(hit.o.p.scope))}</b><br>${esc(hit.o.p.village)} · ${hit.o.p.fit} fit · ${esc(hit.o.p.last_seen)}<br><span>Click to open the filing</span>`
      : `<b>ZIP ${esc(hit.o.z.zip)} · ${esc(hit.o.z.neighborhood)}</b><br>${hit.o.z.n} residential permits at $250K+ · $${(hit.o.z.total / 1e6).toFixed(1)}M declared<br>Height: ${hit.o.z.n} × ${M_PER_PERMIT} m`;
    popup.setLngLat(e.lngLat).setHTML(html).addTo(map); map.triggerRepaint();
  });
  map.on("mouseout", () => { hover = null; popup.remove();
    if (hoverZip) { map.setFeatureState({ source: "wlq-zips", id: hoverZip }, { hover: false }); hoverZip = null; } });
  map.on("click", e => { const hit = pick(e.point); if (hit?.kind === "beam") onPick(hit.o.p.item_key); });

  // ---- camera tour: Boston HQ -> Boston market -> Falmouth office -> Falmouth radar ----
  const VIEWS = { falmouth: { center: FAL, zoom: 11.2, pitch: 58, bearing: -18 }, boston: { center: [-71.075, 42.33], zoom: 11.8, pitch: 55, bearing: 15 },
    both: { center: [-70.85, 41.95], zoom: 8.3, pitch: 40, bearing: 0 } };
  let touring = false;
  const settle = () => new Promise(r => map.once("moveend", r));
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const stopTour = () => { if (touring) { touring = false; map.stop(); caption(""); } };
  ["mousedown", "touchstart", "wheel"].forEach(ev => map.getCanvasContainer().addEventListener(ev, stopTour, { passive: true }));
  async function tour() {
    if (touring) return stopTour();
    touring = true;
    const steps = [
      [{ center: HQ, zoom: 15.8, pitch: 62, bearing: -28, duration: 2600 }, "Longfellow HQ, 549 Columbus Ave in the South End"],
      [{ center: [-71.075, 42.33], zoom: 11.9, pitch: 58, bearing: 18, duration: 3200 }, `Boston: each block is a ZIP code's real boundary, raised ${M_PER_PERMIT} m for every residential permit at $250K+ in the last 12 months`],
      [{ center: FAL_OFFICE, zoom: 15, pitch: 60, bearing: -12, duration: 5200, curve: 1.6 }, "Falmouth office, 850 Main St. 5 of Longfellow's 13 published projects are in Falmouth, counting Woods Hole"],
      [{ center: FAL, zoom: 11.3, pitch: 60, bearing: -24, duration: 3200 }, `Falmouth: ${pts.length} filings, each beam's height is its rank score. Strong fits pulse.`],
    ];
    for (const [cam, text] of steps) {
      if (!touring) return;
      caption(text); map.flyTo({ ...cam }); await settle(); if (!touring) return; await sleep(reduced() ? 2500 : 1700);
    }
    if (touring && !reduced()) { map.rotateTo(map.getBearing() + 50, { duration: 9000, easing: t => t }); await settle(); }
    touring = false; caption("");
  }

  return {
    map,
    view: k => { stopTour(); map.flyTo({ ...VIEWS[k], duration: 1800 }); },
    tour, isTouring: () => touring,
    resize: () => { map.resize(); map.triggerRepaint(); },
  };
}
