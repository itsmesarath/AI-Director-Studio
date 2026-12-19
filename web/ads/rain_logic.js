// The Add rain card's rules, with no page in them (tested with node --test). Nothing here sends or starts anything.

// Kinds are told apart by the line's dash and a strip of tape: the Studio keeps one accent colour.
export const KINDS = [
  { id: "dry", word: "Dry", dash: "2 4", help: "Nothing lands here, for example under a roof. With Rain passes in front on, the nearer rain still crosses it." },
  { id: "front", word: "In front", dash: "", help: "Nothing lands on it. Without the Camera tick it is a person: rain is never drawn over them." },
  { id: "roof", word: "Roof", dash: "10 4", help: "Stops the far rain. Only soft, sparse hits. With Rain passes in front on, the nearer rain still crosses it." },
  { id: "ground", word: "Ground", dash: "6 3 2 3", help: "Splashes land here. Say what it is: plants, earth or stone. Left open, it is read from the picture." },
  { id: "water", word: "Water", dash: "4 2", help: "Standing water: the clearest splashes, and rings that spread. A pond uses the reflections already in the clip. A puddle gets painted reflections." },
  { id: "drips", word: "Drips edge", dash: "1 3", help: "Where to look for the roof's edge: drops hang from the edge found in the picture inside this shape." },
  { id: "moving", word: "Moving", dash: "12 3 2 3 2 3", help: "A hand or a moving thing, followed by its colours. When it is not found in a frame, nothing lands there." },
];
export const kindOf = (id) => KINDS.find((k) => k.id === id) || KINDS[0];
// What a Ground is made of changes how a drop meets it. "" leaves it to the picture: mostly green is plants, else earth.
export const MATERIALS = [{ id: "", word: "Read from the picture" }, { id: "plants", word: "Plants" }, { id: "earth", word: "Earth" }, { id: "stone", word: "Stone" }];
export const hasMaterial = (kind) => kind === "ground";
export function setMaterial(shape, v) {
  if (!hasMaterial(shape.kind) || !MATERIALS.some((m) => m.id === v)) return false;
  if (v) shape.material = v; else delete shape.material;
  return true;
}
// Pond or puddle. "" leaves it to its size, as drawn (waterBodies).
export const BODIES = [{ id: "", word: "Left open" }, { id: "pond", word: "Pond" }, { id: "puddle", word: "Puddle" }];
export const hasBody = (kind) => kind === "water";
export function setBody(shape, v) {
  if (!hasBody(shape.kind) || !BODIES.some((b) => b.id === v)) return false;
  if (v) shape.body = v; else delete shape.body;
  return true;
}
export const MAX_SHAPES = 64, MAX_POINTS = 64;

const clip = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const round = (v) => Math.round(v * 10) / 10;

export function newShape(map, kind, atFrame = 0) {
  if (map.shapes.length >= MAX_SHAPES) return null;
  let i = map.shapes.length + 1;
  while (map.shapes.some((s) => s.id === `s${i}`)) i += 1;
  const s = { id: `s${i}`, kind, label: kindOf(kind).word, points: [] };
  if (kind === "moving") s.at_f = atFrame;
  map.shapes.push(s);
  return s;
}
export function addPoint(map, shape, x, y) {
  if (shape.points.length >= MAX_POINTS) return false;
  shape.points.push([round(clip(x, 0, map.width)), round(clip(y, 0, map.height))]);
  return true;
}
// A point beside an edge of a finished outline goes into that edge: at the end of the list it would cut a wedge out of the shape.
// `reach` is in the take's pixels; 0 while an outline is first drawn, which keeps the order of the clicks.
export const EDGE_PX = 10;
export const edgeReach = (mapWidth, shownWidth, zoom = 1) => (shownWidth > 0 ? (EDGE_PX * mapWidth) / shownWidth / zoom : 0);
export function insertPoint(map, shape, x, y, reach) {
  const pts = shape.points;
  if (!addPoint(map, shape, x, y)) return false;
  const n = pts.length - 1, q = pts[n];
  let best = reach, at = -1;
  for (let i = 0; n >= 3 && i < n; i++) {
    const a = pts[i], b = pts[(i + 1) % n], dx = b[0] - a[0], dy = b[1] - a[1];
    const k = clip(((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1), far = Math.hypot(q[0] - a[0] - k * dx, q[1] - a[1] - k * dy);
    if (far < best) { best = far; at = i; }
  }
  if (at >= 0) pts.splice(at + 1, 0, pts.pop());
  return true;
}
export function movePoint(map, shape, i, x, y) { shape.points[i] = [round(clip(x, 0, map.width)), round(clip(y, 0, map.height))]; }
export const removePoint = (shape, i) => { shape.points.splice(i, 1); };
export const removeShape = (map, id) => { map.shapes = map.shapes.filter((s) => s.id !== id); };
export function setKind(shape, kind, atFrame = 0) {
  const was = kindOf(shape.kind).word;
  shape.kind = kind;
  if (!shape.label || shape.label === was) shape.label = kindOf(kind).word;
  if (kind === "moving") { if (shape.at_f == null) shape.at_f = atFrame; delete shape.anchor; } else delete shape.at_f;  // a moving thing cannot hold the camera
  if (!hasMaterial(kind)) delete shape.material;
  if (!hasBody(kind)) delete shape.body;
}

// A map can be saved when every shape has at least three points.
export function mapProblem(map) {
  if (!map.shapes.length) return "Draw at least one shape on the frame.";
  const short = map.shapes.find((s) => s.points.length < 3);
  return short ? `${short.label} needs at least three points.` : "";
}
// A map as the values the server keeps of it (ads/rain.py's clean_map), in one fixed order. The order a shape's fields were set in, what
// its kind does not have, and spaces in a name that the server takes out are no change.
const tidy = (s) => [...((s.label || "").trim().split(/\s+/).join(" ") || kindOf(s.kind).word)].slice(0, 40).join("").trimEnd();
export const mapKey = (map) => JSON.stringify((map?.shapes || []).map((s) => [s.id, s.kind, tidy(s), s.points, s.kind !== "moving" && s.anchor === true,
  (hasMaterial(s.kind) && s.material) || "", (hasBody(s.kind) && s.body) || "", s.kind === "moving" ? s.at_f || 0 : 0]));
export const sameMap = (a, b) => mapKey(a) === mapKey(b);
// What the camera's path is measured with, as in ads/rainrun.py's _camera_key. Any other change leaves a measured path, and the owner's
// word on it, as they are.
export const cameraKey = (map) => JSON.stringify((map?.shapes || []).map((s) => [s.id, s.kind, s.points, !!s.anchor]));
// What is said when a save has ended. running: Add rain was pressed, and its run waits for the save.
export const savedWords = (same, running = false) => (same ? "The map is saved with this take."
  : `The map was saved as it was when you pressed. What you changed since is not saved yet.${running ? " Nothing was started." : ""}`);
export const SETTING_CHANGED_WORDS = "The map is saved. A setting was changed after you pressed, so nothing was started. Press again when it is right.";
// What the vision step's answer hangs on. Names, materials and Pond or Puddle change nothing it makes, and Dry and Drips edge are zones.
export const shapesKey = (map) => JSON.stringify((map?.shapes || []).filter((s) => s.kind !== "dry" && s.kind !== "drips").map((s) => [s.id, s.kind, s.points, s.kind === "moving" ? s.at_f || 0 : 0, !!s.anchor]));

// Pond or puddle, by the same rule as ads/rain.py's water_bodies (tests/fixtures/rain_bodies.json holds them equal). The owner's choice
// wins. Shapes left open whose boxes touch, or nearly, are one water: a pond when their drawn area is enough of the frame.
const POND_SHARE = 0.05, WATER_GAP = 0.02;
export function waterBodies(map) {
  const frame = map.width * map.height, gap = WATER_GAP * map.width, out = {};
  const rows = map.shapes.filter((s) => hasBody(s.kind)).map((s) => {
    const p = s.points, xs = p.map((q) => q[0]), ys = p.map((q) => q[1]);
    const area = p.length < 3 ? 0 : Math.abs(p.reduce((a, q, i) => { const r = p[(i + 1) % p.length]; return a + q[0] * r[1] - r[0] * q[1]; }, 0)) / 2;
    return { id: s.id, body: s.body, area, box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] };
  });
  for (const r of rows) if (r.body) out[r.id] = { is: r.body, by: "owner", share: r.area / frame };
  const near = (a, b) => a.box[0] - b.box[2] <= gap && b.box[0] - a.box[2] <= gap && a.box[1] - b.box[3] <= gap && b.box[1] - a.box[3] <= gap;
  let open = rows.filter((r) => !r.body);
  while (open.length) {
    const group = [open[0]];
    open = open.slice(1);
    for (const a of group) { group.push(...open.filter((b) => near(a, b))); open = open.filter((b) => !group.includes(b)); }   // the group grows while it is walked
    const share = group.reduce((a, r) => a + r.area, 0) / frame;
    for (const r of group) out[r.id] = { is: share >= POND_SHARE ? "pond" : "puddle", by: "size", share };
  }
  return out;
}
export function bodyWords(b) {
  if (!b || b.by !== "size") return "";
  const pct = b.share * 100;
  return `Read from its size: ${b.is} (${pct >= 10 ? Math.round(pct) : Math.floor(pct * 10 + 1e-6) / 10} % of the frame)`;
}

// Where a frame-0 point is in frame f, by the measured path (2 x 3). Without a path it stays where it was drawn.
export function carried(path, f, q) {
  const m = path && path[Math.min(f, path.length - 1)];
  return m ? [m[0][0] * q[0] + m[0][1] * q[1] + m[0][2], m[1][0] * q[0] + m[1][1] * q[1] + m[1][2]] : q;
}
export const pathOf = (camera, id) => (camera ? (camera.surfaces || {})[id] || camera.path : null);

export function setting(v) {
  const n = Number(v);
  return v !== "" && v != null && Number.isFinite(n) ? clip(Math.round(n * 10) / 10, 0, 2) : 1;
}
// Rain passes in front: on unless the owner turned it off. Settings kept before the switch existed read as on.
export const inFront = (settings) => !(settings && settings.in_front === false);
// Cut people out: the same. It is always sent, so a box that is not ticked is never read as on.
export const cutOut = (settings) => !(settings && settings.cutout === false);
export const rainSettings = ({ amount, wind, splashes, front, cutout }) => ({ amount: setting(amount), wind: setting(wind), splashes: setting(splashes), in_front: !!front, cutout: cutout !== false });
// A blank or out-of-range box is said, never read as 0: a run on Amount 0 would be a re-encoded take with no rain.
export function settingProblem(rows) {
  for (const [label, v] of rows) {
    if (v == null) continue;
    const n = Number(v);
    if (String(v).trim() === "" || !Number.isFinite(n) || n < 0 || n > 2) return `${label} has to be a number from 0 to 2.`;
    if (label === "Amount" && n === 0) return "Amount is 0, so there would be no rain to add.";
  }
  return "";
}

// ---- drawing on the frame. A moving thing belongs to the frame it was drawn on; everything else to frame 0.
export const canEdit = (s, f) => (s.kind === "moving" ? f === (s.at_f || 0) : f === 0);
export const shownOn = (s, f) => s.kind !== "moving" || f === (s.at_f || 0);
export const DOUBLE_MS = 450;
// What a press on the frame does. While a shape is being drawn every click is a point of it, even over another shape.
export function pressOn({ point, other, selected, drawing, last, now, f }) {
  if (point != null && selected) {
    if (!canEdit(selected, f)) return { do: "wrong_frame" };
    if (last && last.id === selected.id && last.i === point && now - last.t < DOUBLE_MS) return { do: "remove", i: point };
    return { do: "drag", i: point };
  }
  if (selected && drawing === selected.id) return canEdit(selected, f) ? { do: "add" } : { do: "wrong_frame" };
  if (other && (!selected || other !== selected.id)) return { do: "select", id: other };
  return { do: "none" };
}
// A suggestion joins the map as new shapes with their own ids: what the owner drew is never replaced.
export function mergeSuggested(map, suggestion) {
  let added = 0;
  for (const s of suggestion.shapes || []) {
    if (map.shapes.length >= MAX_SHAPES) break;
    if (map.shapes.some((x) => x.kind === s.kind && JSON.stringify(x.points) === JSON.stringify(s.points))) continue;
    const row = newShape(map, s.kind, s.at_f || 0);
    row.label = s.label;
    row.points = s.points.map((q) => [...q]);
    added += 1;
  }
  return added;
}
export const jobHere = (job, shot, take) => !!job && job.shot === shot && job.take === take;
// What the measuring could not do, in the server's own words.
export function cameraNotes(c) {
  if (!c) return [];
  const out = [...((c.check && c.check.warnings) || [])];
  for (const x of c.fallbacks || []) out.push(`${x.label}: ${x.why}, so it follows the camera instead.`);
  return out;
}
export const needsCameraWord = (c) => !!(c && c.check && (c.check.lost_frames > 0 || c.check.end_match < 0.35));
// Sizes in the map's own pixels that come out the same on screen, however wide the take is drawn and however far it is zoomed in.
export function onScreen(mapWidth, shownWidth, zoom = 1) {
  const k = (shownWidth > 0 ? mapWidth / shownWidth : 1) / (zoom > 0 ? zoom : 1);
  return { font: 13 * k, stroke: 3 * k, handle: 7 * k, gap: 4 * k };
}

// ---- zoom (the owner asked for it, 2026-12-01: "more precise plotting"). A view is how far in the picture is (1: all of it) and the
// point of the take, in its own pixels, at the picture's top left corner. It never shows anything past the picture's edge.
export const ZOOM_STEPS = [1, 1.5, 2, 3, 4, 6, 8], ZOOM_MAX = ZOOM_STEPS[ZOOM_STEPS.length - 1];
const WHEEL_MOST = 1.5;   // one wheel event zooms by this much at most: a fast flick never jumps
export const fitView = () => ({ z: 1, x: 0, y: 0 });
export function clampView(map, v) {
  const z = clip(v && Number.isFinite(v.z) ? v.z : 1, 1, ZOOM_MAX), at = (n, size) => clip(Number.isFinite(n) ? n : 0, 0, size - size / z);
  return { z, x: at(v && v.x, map.width), y: at(v && v.y, map.height) };
}
export const sameView = (a, b) => a.z === b.z && a.x === b.x && a.y === b.y;
// Zoom to `z`, keeping the take's point `at` where it is on screen (until an edge of the picture is met).
export function zoomAt(map, v, z, at) {
  const to = clip(Number.isFinite(z) ? z : v.z, 1, ZOOM_MAX), k = v.z / to;
  return clampView(map, { z: to, x: at[0] - (at[0] - v.x) * k, y: at[1] - (at[1] - v.y) * k });
}
export const panBy = (map, v, dx, dy) => clampView(map, { z: v.z, x: v.x + dx, y: v.y + dy });
export function zoomStep(z, dir) {
  if (dir > 0) return ZOOM_STEPS.find((s) => s > z + 1e-9) ?? ZOOM_MAX;
  return [...ZOOM_STEPS].reverse().find((s) => s < z - 1e-9) ?? 1;
}
// deltaMode 0 counts pixels, 1 lines, 2 pages. A mouse's notch is a big step; a trackpad sends many small ones.
export function wheelZoom(z, deltaY, deltaMode) {
  const px = deltaY * (deltaMode === 1 ? 16 : deltaMode === 2 ? 400 : 1);
  return Number.isFinite(px) ? clip(z * clip(Math.exp(-px * 0.002), 1 / WHEEL_MOST, WHEEL_MOST), 1, ZOOM_MAX) : z;
}
export const viewBoxOf = (map, v) => `${v.x} ${v.y} ${map.width / v.z} ${map.height / v.z}`;
// Where on the take a press at (clientX, clientY) is. `rect` is the picture's box on screen.
export const toMap = (map, v, rect, clientX, clientY) => [v.x + ((clientX - rect.left) / rect.width) * (map.width / v.z), v.y + ((clientY - rect.top) / rect.height) * (map.height / v.z)];
export const zoomWords = (v) => `${Math.round(v.z * 100)}%`;
// The buttons, and + and - on the keyboard: the next step, about the middle of what is on screen.
export const zoomBy = (map, v, dir) => zoomAt(map, v, zoomStep(v.z, dir), [v.x + map.width / v.z / 2, v.y + map.height / v.z / 2]);
export const zoomButtons = (v) => ({ in: v.z < ZOOM_MAX, out: v.z > 1, fit: v.z > 1 });
const inView = (map, v, q) => q[0] >= v.x && q[0] <= v.x + map.width / v.z && q[1] >= v.y && q[1] <= v.y + map.height / v.z;
const keepIn = (map, v, q) => [clip(q[0], v.x, v.x + map.width / v.z), clip(q[1], v.y, v.y + map.height / v.z)];
// A shape asked for by name: the view stays when one of its points is in it. Else its middle comes to the middle, zoomed out only as
// far as it takes to show every point, with a little room round them for the handles.
const ROOM = 0.92;
export function viewOn(map, v, points) {
  if (!points.length || points.some((q) => inView(map, v, q))) return v;
  const xs = points.map((q) => clip(q[0], 0, map.width)), ys = points.map((q) => clip(q[1], 0, map.height));
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const z = Math.max(1, Math.min(v.z, (map.width * ROOM) / (x1 - x0 || 1), (map.height * ROOM) / (y1 - y0 || 1)));
  return clampView(map, { z, x: (x0 + x1 - map.width / z) / 2, y: (y0 + y1 - map.height / z) / 2 });
}
// Where a shape's name is written: by its first point in view, wholly inside the view. null: none of it is in view. `width`: the name's.
export function labelAt(map, v, points, size, width) {
  const q = points.find((p) => inView(map, v, p));
  if (!q) return null;
  const left = v.x + size.gap, top = v.y + size.font + size.gap;
  return [clip(q[0] + size.gap, left, Math.max(left, v.x + map.width / v.z - size.gap - width)), clip(q[1] - size.gap, top, Math.max(top, v.y + map.height / v.z - size.gap - size.font / 3))];
}

// ---- pressing on the picture. A press is one pointer, from down to up; what it does is decided here. Screen px, whatever the zoom.
export const CLICK_PX = 4, DRAG_PX = 3;
const HELD = { 0: 1, 1: 4 };   // the left and the middle button's own bit in event.buttons
// e: { id, button, buttons, primary, x, y, t }. busy: another pointer is down. point, from: the handle under it and where that point is.
// other: the shape under it. at: the place on the take. ready: the frame on screen is the one the points belong to (canPlace).
export function pressStart(e, { busy = false, point = null, other = null, from = null, at = null, view, ready = true }) {
  if (busy || !e.primary || !HELD[e.button]) return null;
  return { kind: e.button === 1 ? "pan" : point != null ? "handle" : "click", id: e.id, button: e.button, x: e.x, y: e.y, t: e.t, view, point, other, from, at, ready, moved: false };
}
// -> { press, do: "none" | "pan" (view) | "drag" (at) | "release" | "cancel" }. `rect`: the picture's box on screen.
export function pressMove(press, e, map, rect) {
  if (!press || e.id !== press.id) return { press, do: "none" };
  if (!(e.buttons & HELD[press.button])) return { press, do: e.buttons ? "release" : "cancel" };   // its button is up: let go while another is down, or never seen
  const dx = e.x - press.x, dy = e.y - press.y, far = Math.hypot(dx, dy), v = press.view;
  const p = press.kind === "click" && v.z > 1 && far >= CLICK_PX ? { ...press, kind: "pan" } : press;
  // a pan is worked out from the view it began with, and a point keeps its distance from the pointer: neither drifts nor jumps
  if (p.kind === "pan") return { press: p, do: "pan", view: panBy(map, v, (-dx / rect.width) * (map.width / v.z), (-dy / rect.height) * (map.height / v.z)) };
  if (p.kind !== "handle" || !p.ready || !(p.moved || far >= DRAG_PX)) return { press: p, do: "none" };
  const q = toMap(map, v, rect, e.x, e.y);
  return { press: { ...p, moved: true }, do: "drag", at: keepIn(map, v, [q[0] + p.from[0] - p.at[0], q[1] + p.from[1] - p.at[1]]) };
}
// -> { do, last } and what it needs: pressOn's answers, or "quiet" (nothing), "moved", "restore" (i, to) and "loading". `last` is the
// first half of a double click, and only a still press on a handle leaves one.
export function pressEnd(press, { cancelled = false, selected = null, drawing = null, last = null, f = 0 }) {
  if (press.kind === "handle" && press.moved) return { do: cancelled ? "restore" : "moved", i: press.point, to: press.from, last: null };
  if (cancelled || press.kind === "pan") return { do: "quiet", last: null };
  const a = pressOn({ point: press.point, other: press.other, selected, drawing, last, now: press.t, f });
  if (!press.ready && ["add", "remove", "drag"].includes(a.do)) return { do: "loading", last: null };
  return a.do === "drag" ? { do: "quiet", last: { id: selected.id, i: press.point, t: press.t } } : { ...a, at: press.at, last: null };
}

// ---- the wheel. One spin of it does one thing to its end (a pause of more than 300 ms): it zooms, or it scrolls the card.
export const WHEEL_PAUSE = 300;
// e: the event's deltaY, deltaMode, ctrlKey, cancelable and timeStamp, and over: false beside the picture. Ctrl and the wheel (a pinch
// too) over the picture always zoom. A plain wheel zooms a picture in focus, when its first event would change the view.
// -> { gesture (for the next event), z: the new zoom or null, prevent }
export function wheelDoes(gesture, e, focused, view) {
  const on = gesture && e.timeStamp - gesture.t <= WHEEL_PAUSE ? gesture.does : null, over = e.over !== false, keep = (does) => (does ? { does, t: e.timeStamp } : null);
  if (!e.deltaY) return { gesture: keep(on), z: null, prevent: false };
  if (!e.cancelable) return { gesture: keep(on || "scroll"), z: null, prevent: false };
  const z = wheelZoom(view.z, e.deltaY, e.deltaMode), does = e.ctrlKey && over ? "zoom" : on || (over && focused && z !== view.z ? "zoom" : "scroll");
  return { gesture: keep(does), z: does === "zoom" && over ? z : null, prevent: does === "zoom" };
}

// ---- the keys of a picture in focus: + or =, - or _, 0 and the arrows, on the number pad too. Escape still closes the card.
const KEY = new Map([["+", "in"], ["=", "in"], ["-", "out"], ["_", "out"], ["0", "fit"], ["NumpadAdd", "in"], ["NumpadSubtract", "out"], ["Numpad0", "fit"]]);
const ARROW = new Map([["ArrowLeft", [-1, 0]], ["ArrowRight", [1, 0]], ["ArrowUp", [0, -1]], ["ArrowDown", [0, 1]]]);
const KEY_PAN = 0.1;   // of what is on screen
export function viewKey(e) {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  const to = ARROW.get(e.key), does = KEY.get(e.key) || KEY.get(e.code);
  return to ? { do: "pan", dx: to[0], dy: to[1] } : does ? { do: does } : null;
}
// `held`: the arrow that panned when it was pressed and is still down. At the edge it stops there and does not go on to scroll the card;
// an arrow that had nowhere to go when it was pressed scrolls the card as usual.
export function keyDoes(map, v, e, held = null) {
  const a = viewKey(e);
  if (!a) return { view: v, prevent: false, held: null };
  const view = a.do === "pan" ? panBy(map, v, (a.dx * KEY_PAN * map.width) / v.z, (a.dy * KEY_PAN * map.height) / v.z) : a.do === "fit" ? fitView() : zoomBy(map, v, a.do === "in" ? 1 : -1);
  const mine = a.do !== "pan" || !sameView(view, v) || (!!e.repeat && held === e.key);
  return { view, prevent: mine, held: mine && a.do === "pan" ? e.key : null };
}

// ---- which picture of a frame. `showing` is what is on screen: { frame, full } or null. Points are placed only on the frame they belong to.
export const canPlace = (f, showing) => !!showing && showing.frame === f;
export const loadingWords = (f) => `Frame ${f} is still loading. Place points when it shows.`;
export const notShownWords = (f, why) => `Frame ${f} could not be shown. ${why}`;
export const AGAIN_WORDS = " It is asked for once more.";
export const sharpWords = (f, why) => `Frame ${f} is shown small for now. ${why}`;
export const canDo = (card, what) => !!(card && Array.isArray(card.can) && card.can.includes(what));   // what this server can do: a server from before this says nothing
export const frameKey = (frame, full) => `${frame}${full ? " full" : ""}`;
// What to ask for next, or null. The small frame first (frame 0 is always full size), then the sharp one when the small one would look
// soft here. One of each on its way at a time. `refused` (frameKeys) are not asked for again until the owner chooses a frame or the gate changes;
// a small frame that failed is also asked for once by each press that needs it.
export function frameWanted({ f, showing, card, shownWidth, zoom, dpr, pending = [], refused = [] }) {
  const full = canPlace(f, showing);
  if (full && (showing.full || !canDo(card, "full") || !(card.width > card.strip_w) || !(shownWidth * zoom * dpr > card.strip_w))) return null;
  return pending.some((p) => p.full === full) || refused.includes(frameKey(f, full)) ? null : { frame: f, full };
}
export const takesPicture = (got, f, showing) => got.frame === f && (!canPlace(f, showing) || (got.full && !showing.full));   // else it came too late
export const retryFrames = (was, now) => !!was && was !== now;   // the gate changed. From open to held only says why a frame was refused
export const draftKey = (name, shot, take) => `ads.rain.draft.${name}.${shot}.${take}`;

// Phase C: the vision step comes first (following the shapes with SAM 2.1 small, reading the depth with Video Depth Anything Small).
// Phase D adds the finer outlines, which people are cut out with.
const STAGES = { masks: "Following the shapes", depth: "Reading depth", fine: "Cutting people out", camera: "Measuring the camera", picture: "Reading the picture", drawing: "Drawing the rain", finishing: "Finishing" };
export function progress(job) {
  if (!job || job.status !== "running") return null;
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0;
  return { pct, word: job.stopping ? "Stopping" : `${STAGES[job.stage] || "Starting"}${job.total ? `: ${pct}%` : ""}` };
}
// Phase C.3: a take that cuts or dissolves to another shot. The map was drawn on the first shot, so rain is never laid past it: the run is
// refused, a preview is allowed only before the cut, and the map is not drawn on a frame of the other shot. A take nobody could look at
// for a cut (the card was read while ComfyUI rendered, or the take could not be read) starts nothing until the look at the gate brings it.
const cutAt = (card) => (card && card.cut && card.cut.frame != null ? card.cut.frame : null);
const unchecked = (card) => !!(card && card.cut && card.cut.checked === false);
export const CUT_UNCHECKED_WORDS = "The Studio has not looked at this take for a cut to another shot yet, so rain cannot start. It looks when ComfyUI is not rendering.";
export function previewAllowed(card, f) {
  if (unchecked(card)) return { ok: false, words: CUT_UNCHECKED_WORDS };
  const at = cutAt(card);
  if (at == null || f < at) return { ok: true, words: "" };
  const then = at > 1 ? `Preview a frame before ${at}.` : at === 1 ? "Only frame 0 lies before it." : "No frame of this take lies before it.";
  return { ok: false, words: `Frame ${f} is at or after the ${card.cut.kind === "dissolve" ? "dissolve" : "cut"} at frame ${at}: it is another shot, and the map was drawn on the first. ${then}` };
}
export function mapShownAt(card, f) {
  const at = cutAt(card);
  return at == null || f < at ? { shown: true, words: "" } : { shown: false, words: `Another shot from frame ${at}: the map is not carried past it.` };
}
// Points, and the frame a moving thing is drawn on: only where the map is shown. A shape nobody can see is never drawn or changed.
export function drawAllowed(card, f) {
  const m = mapShownAt(card, f), at = cutAt(card);
  return m.shown ? { ok: true, words: "" } : { ok: false, words: `${m.words} Nothing can be drawn there.${at > 0 ? ` Go to a frame before ${at}.` : ""}` };
}

// The states of the card: what the press would do, and why it cannot.
export function cardState(card, job, problem, here = true) {
  if (job && job.status === "running") return here ? "running" : "elsewhere";
  if (cutAt(card) != null) return "cut";
  if (card && card.blocked) return "blocked";
  if (unchecked(card)) return "unchecked";
  if (problem) return "no_map";
  if (here && job && (job.status === "failed" || job.status === "stopped") && job.mode === "run") return "failed";
  return "ready";
}
export const STATE_WORDS = {
  ready: "Ready. One press adds one new draft take. Nothing is kept by itself.",
  no_map: "Draw the map first.",
  running: "Rain is being drawn. You can stop it.",
  blocked: "Rain cannot start now.",
  cut: "This take changes to another shot, so rain cannot be added to all of it.",
  unchecked: CUT_UNCHECKED_WORDS,
  failed: "The last run left no take. Nothing was retried.",
};
// Everything the card's buttons and state line show, from the card, the job and the frame on screen (rain.js only paints it).
// mustAccept: the camera path needs the owner's tick and it is not ticked.
export function cardView(card, job, problem, here, f, mustAccept = false) {
  const st = cardState(card, job, problem, here), pv = previewAllowed(card, f), m = mapShownAt(card, f);
  const busy = st === "running" || st === "elsewhere", blocked = !!(card && card.blocked);
  const text = st === "cut" ? card.cut.words : st === "blocked" ? card.blocked : st === "failed" ? (job && job.error) || STATE_WORDS.failed : st === "no_map" ? problem
    : st === "elsewhere" ? `Rain is being added to ${job.shot}, take ${job.take}. One at a time.` : STATE_WORDS[st];
  return { state: st, text, warn: ["blocked", "failed", "cut", "unchecked"].includes(st), busy,
    go: !(busy || blocked || st === "cut" || st === "unchecked" || !!problem || mustAccept),
    preview: !(busy || blocked || !!problem || !pv.ok), previewWords: pv.words,
    map: m.shown, cutNote: [m.words, pv.ok ? "" : pv.words].filter(Boolean).join(" "), lookAgain: blocked };
}
// What the rain uses: the processor, and the graphics card only for the vision step, and only while nothing else needs it.
export const USES_WORDS = "The processor, and the graphics card for a few minutes while nothing else needs it. ComfyUI always goes first.";

// One plain line on the vision step: what the last job did (the page gives the job only while the map and the switches are still what
// it was started with), else what the next press will do. changed: the map is not the one the server looked at; the server has the last word.
const CARD_FREE = "on the graphics card when it is free (a few minutes)";
export function visionLine(card, job, { changed = false, cutout = false } = {}) {
  if (job && job.status === "done" && job.vision && job.vision.words) return job.vision.words;
  const v = (card && card.vision) || {}, fine = cutout ? v.fine : null;
  if (!v.installed) return "The vision models are not installed, so the shapes follow the camera as before.";
  if (!v.on) return "Vision is off: the shapes follow the camera as before.";
  if (cutAt(card) != null) return "The vision step is not used on a take that changes to another shot: the shapes follow the camera as before.";
  if (changed) return `The map has changed. Its shapes will be checked again on the next press, ${CARD_FREE}.`;
  const none = fine === "none" || fine === "unavailable" || (fine === "ready" && v.fine_why), make = !!fine && !none && fine !== "ready";
  if (v.depth !== "ready" || (v.masks !== "ready" && v.masks !== "none")) return `The shapes are followed and the depth is read first${make ? ", then finer outlines are made for cutting people out" : ""}, ${CARD_FREE}.`;
  if (make) return `Shapes and depth are ready. The finer outlines for cutting people out are made first, ${CARD_FREE}.`;
  return `${fine === "ready" && !none ? "Shapes, depth and finer outlines" : "Shapes and depth"} are ready for this map: the preview and the run use them.${none ? " Nothing will be cut out." : ""}`;
}

// ---- Cut people out (Phase D). What is said comes from the rain worker's own record of what it drew: a job's vision.cutout, or a take's
// provenance.rain.vision.cutout. It never says that anyone is dry: the checks behind it compare outlines, and the owner looks.
export const RESTART_WORDS = "Restart ComfyUI to use this.";
export const restartLine = (card) => (canDo(card, "cutout") && canDo(card, "body") && canDo(card, "full") ? "" : `Cut people out, Pond or Puddle and sharper frames are new. ${RESTART_WORDS}`);
const listed = (names) => (names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] || "");
const ended = (why) => String(why || "").trim().replace(/\.+$/, "");
const sentence = (why) => { const t = ended(why); return t ? `${t[0].toUpperCase()}${t.slice(1)}.` : ""; };
// The box: is it there, can it be used, and why not. The owner's tick stays as it is, and is sent, whatever this says.
export function cutoutView(card, map, visionOn, changed = false) {
  if (!canDo(card, "cutout")) return { shown: false, on: false, why: "" };
  const v = card.vision || {}, person = map.shapes.some((s) => s.kind === "moving" || (s.kind === "front" && !s.anchor));
  const why = !v.installed ? "The vision models are not installed" : cutAt(card) != null ? "This take changes to another shot" : !visionOn ? "Follow the shapes and read depth is off" : !person ? "The map has no Moving shape, and no In front shape without Camera" : "";
  if (why) return { shown: true, on: false, why: `${why}, so nobody can be cut out. Your choice is kept.` };
  return { shown: true, on: true, why: changed || v.fine === "off" ? "" : sentence(v.fine_why) };
}
// An old take says only what it was made without. How the switch stands now is the card's to say, and only while it is ticked and can be used.
export const withoutWords = (takeN) => `Take ${takeN} was made without Cut people out.`;
export const newSwitchWords = (takeN) => `Cut people out is new and is on. Take ${takeN} was made without it.`;
const wasCut = (c, x) => c.used === true && x.cut === true;
// The messages, for the card and for the take: [{ text, warn, look: a frame to check, or null }]. takeN: the rain take the record is of.
export function cutoutLines(vision, takeN = null) {
  const c = vision && vision.cutout, row = (text, warn = false, look = null) => ({ text, warn, look });
  if (!c) return takeN == null ? [] : [row(withoutWords(takeN))];
  if (!c.requested) return [row("Cut people out was off.")];
  const shapes = c.shapes || [], out = shapes.map((x) => {
    const look = Number.isInteger(x.look) ? x.look : null;
    if (wasCut(c, x)) return row(`Cut out: ${x.label}.${look == null ? "" : ` Check frame ${look} in Cut-out only.`}`, false, look);
    return row(`${x.label} was not cut out${ended(x.why) ? `: ${ended(x.why)}` : ""}. Its area is kept dry as before.`, true, look);
  });
  if (!c.used && (c.words || !out.length) && !shapes.some((x) => x.why === c.words)) out.unshift(row(sentence(c.words) || "Nothing was cut out.", !!shapes.length));   // with nobody on the map it is no fault
  for (const d of c.dry_beside || []) out.push(row(`Dry zone ${d.dry} ends beside ${d.cut}: its straight edge may show. Draw it along the real floor edge (zoom in).`, true));
  return out;
}
export function leftOut(vision) {
  const c = vision && vision.cutout, names = c && c.requested ? (c.shapes || []).filter((x) => !wasCut(c, x)).map((x) => x.label) : [];
  return names.length ? `Not cut out: ${listed(names)}.` : "";
}
// The preview under the frame. pv: { frame, key: what it was made from (null: it was started before this card was opened, so the page
// cannot know), cut: its own cut-out picture or null, cutout: the worker's record, gone: why its cut-out picture is no longer there }. keyNow: what a press would be made from now.
export function previewView(pv, keyNow) {
  if (!pv) return { shown: false, caption: "", cut: false, words: "" };
  const c = pv.cutout, caption = `Preview of frame ${pv.frame}${pv.key == null ? ". It was started before this card was opened: the map or settings may be different now."
    : pv.key === keyNow ? "" : ". The map or settings have changed since this preview."}`;
  if (pv.cut) return { shown: true, caption, cut: true, words: `Shows frame ${pv.frame} only. Check other frames too. Green is only for checking and is not added to the take.` };
  const why = c && !c.used ? (c.requested && (c.shapes || []).filter((x) => x.why).map((x) => `${x.label}: ${ended(x.why)}.`).join(" ")) || sentence(c.words) : "";
  return { shown: true, caption, cut: false, words: pv.gone || (c && !c.used ? `Nobody was cut out, so there is nothing to show. ${why}`.trim() : "The cut-out picture of this preview is not there.") };
}

// What the vision step's checks found, as warnings (like cameraNotes). `v` is a job's or a take's vision record.
export function visionNotes(v) {
  if (!v) return [];
  const out = [], c = v.checks || {};
  for (const [, x] of Object.entries(c.flicker || {})) {
    // the worker's own reason first: a shape lost for 20 frames also jumps twice, at each end of the loss, and the loss is what was wrong
    if (x.use === false) out.push(x.why ? `${x.label}: ${x.why}, so it follows the camera instead.` : x.low ? `${x.label}: its outline jumped in ${x.low} of ${c.frames || "the"} frames, so it follows the camera instead.` : `${x.label}: it was not followed well, so it follows the camera instead.`);
  }
  const carried = c.roof_carried || [];
  if (carried.length) out.push(`${listed(carried)}: the camera could not be followed, so it moves with the roof.`);
  if ((c.people_max || 0) > 2) out.push(`Rain touched a person in ${c.people_frames || 1} frame${c.people_frames === 1 ? "" : "s"}. Look at the preview.`);
  // the check measures where the map says the people are: past a cut, or where neither the camera's path nor a mask holds, it cannot say
  if ((c.people_unvouched || 0) > 0) {
    const from = c.people_unvouched_from || 0;
    const toEnd = c.frames != null && c.people_unvouched === c.frames + 1 - from;   // checks.frames is the take's last frame
    if (from > 0 && toEnd) out.push(`Rain on people was checked on frames 0 to ${from - 1} only. From frame ${from} the map may not lie on them: look at those frames.`);
    else if (c.people_checked > 0) out.push(`Rain on people could not be checked on ${c.people_unvouched} frame${c.people_unvouched === 1 ? "" : "s"}, the first at frame ${from}: the map may not lie on them there. Look at those frames.`);
    else out.push("Rain on people could not be checked on any frame: the map may not lie on them. Look at the whole take.");
  }
  const pv = c.preview || {}, changed = pv.changed || [];
  if (pv.compared && !pv.equal) out.push(`The run's frame ${pv.frame} is not the preview you saw.`);
  if (!pv.compared && pv.seen) {   // a preview was seen and could not be compared: never passed over in silence
    const said = changed.length ? `, because something changed after it: ${listed(changed)}.` : `: ${ended(pv.why) || "the two could not be matched"}.`;
    out.push(`The preview you saw was not compared with the take${said}`);
  }
  if (c.depth_jitter_p95 != null && c.depth_jitter_p95 > 0.03) out.push("The depth reading flickers; check far rain at the back.");
  return out;
}
