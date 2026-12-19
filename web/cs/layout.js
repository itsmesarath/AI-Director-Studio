// Board geometry. Pure functions, no DOM, no side effects (tested with node --test).
// Positions are computed from scene + order every time; they are never stored in the project.

export const CARD = { w: 216, h: 232, gapX: 56, gapY: 40, laneHead: 36, lanePad: 16, pad: 24 };

const num = (v, d = 0) => { const n = parseFloat(v); return Number.isFinite(n) ? n : d; };

export function orderedShots(shots) {
  return [...(shots || [])].sort((a, b) => (num(a.scene, 1) - num(b.scene, 1)) || (num(a.order) - num(b.order)));
}

export function sceneGroups(shots) {
  const groups = [];
  const byKey = new Map();
  for (const s of orderedShots(shots)) {
    const k = String(s.scene ?? 1);
    if (!byKey.has(k)) { const g = { scene: s.scene ?? 1, shots: [] }; byKey.set(k, g); groups.push(g); }
    byKey.get(k).shots.push(s);
  }
  return groups;
}

export function colsFor(viewWidth, card = CARD) {
  const usable = Math.max(0, viewWidth - 2 * (card.pad + card.lanePad));
  return Math.max(3, Math.floor((usable + card.gapX) / (card.w + card.gapX)));
}

// cols: cards per row inside a lane (rows wrap; the arrow then turns down to the next row).
export function computeLayout(shots, scenes = [], opts = {}) {
  const c = { ...CARD, ...(opts.card || {}) };
  const cols = Math.max(1, opts.cols || Infinity);
  const titles = new Map((scenes || []).map((sc) => [String(sc.id), sc]));
  const cards = [], lanes = [], arrows = [];
  let y = c.pad, width = 0;
  for (const g of sceneGroups(shots)) {
    const rows = Math.max(1, Math.ceil(g.shots.length / (Number.isFinite(cols) ? cols : g.shots.length || 1)));
    const perRow = Number.isFinite(cols) ? Math.min(cols, g.shots.length) : g.shots.length;
    const laneH = c.laneHead + rows * c.h + (rows - 1) * c.gapY + c.lanePad;
    const laneW = 2 * c.lanePad + perRow * c.w + Math.max(0, perRow - 1) * c.gapX;
    const sc = titles.get(String(g.scene)) || {};
    const total = g.shots.reduce((a, s) => a + num(s.length_s), 0);
    lanes.push({ scene: g.scene, x: c.pad, y, w: laneW, h: laneH, title: sc.title || "", idea: sc.idea || "", count: g.shots.length, total_s: Math.round(total * 10) / 10 });
    g.shots.forEach((s, i) => {
      const r = Number.isFinite(cols) ? Math.floor(i / cols) : 0, k = Number.isFinite(cols) ? i % cols : i;
      cards.push({ id: s.id, scene: g.scene, index: i, row: r, col: k, x: c.pad + c.lanePad + k * (c.w + c.gapX), y: y + c.laneHead + r * (c.h + c.gapY), w: c.w, h: c.h });
    });
    width = Math.max(width, c.pad + laneW + c.pad);
    y += laneH + c.gapY;
  }
  const at = new Map(cards.map((k) => [k.id, k]));
  const ordered = orderedShots(shots);
  for (let i = 0; i < ordered.length - 1; i++) {
    const a = at.get(ordered[i].id), b = at.get(ordered[i + 1].id);
    if (!a || !b || String(a.scene) !== String(b.scene)) continue;
    const cut = ordered[i].cut || "cut";
    let path, lx, ly;
    if (a.row === b.row) {
      const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2;
      path = `M ${x1} ${y1} L ${x2 - 6} ${y2}`;
      lx = (x1 + x2) / 2; ly = y1 - 0;
    } else {
      const x1 = a.x + a.w / 2, y1 = a.y + a.h, x2 = b.x + b.w / 2, y2 = b.y, ym = y1 + c.gapY / 2;
      path = `M ${x1} ${y1} L ${x1} ${ym} L ${x2} ${ym} L ${x2} ${y2 - 6}`;
      lx = (x1 + x2) / 2; ly = ym;
    }
    arrows.push({ from: a.id, to: b.id, cut, path, lx, ly, hold: /hold|dissolve/.test(cut) });
  }
  return { cards, lanes, arrows, width, height: y - c.gapY + c.pad, cols };
}

export function clampZoom(z, min = 0.25, max = 2) { return Math.min(max, Math.max(min, Math.round(z * 100) / 100)); }

export function fitView(layout, vw, vh, min = 0.25, max = 1) {
  if (!layout.width || !layout.height || !vw || !vh) return { zoom: 1, x: 0, y: 0 };
  const zoom = clampZoom(Math.floor(Math.min((vw - 16) / layout.width, (vh - 16) / layout.height, max) * 100) / 100, min, 2);
  return { zoom, x: Math.round((vw - layout.width * zoom) / 2), y: Math.round(Math.max(0, (vh - layout.height * zoom) / 2)) };
}

// zoom around a screen point (sx, sy) so that the point under the cursor stays put
export function zoomAt(view, factor, sx, sy) {
  const zoom = clampZoom(view.zoom * factor);
  const k = zoom / view.zoom;
  return { zoom, x: Math.round(sx - (sx - view.x) * k), y: Math.round(sy - (sy - view.y) * k) };
}

// where a card dropped at board x,y lands inside its own lane (index among that lane's shots)
export function dropIndex(layout, id, bx, by) {
  const me = layout.cards.find((k) => k.id === id);
  if (!me) return -1;
  const lane = layout.cards.filter((k) => String(k.scene) === String(me.scene));
  let best = me.index, dist = Infinity;
  for (const k of lane) {
    const d = Math.hypot(k.x + k.w / 2 - bx, k.y + k.h / 2 - by);
    if (d < dist) { dist = d; best = k.index; }
  }
  return best;
}

// new order numbers after moving `id` to position `to` inside its scene. Returns [{id, order}] for every shot
// whose order changes. Orders stay global and increasing across scenes.
export function reorder(shots, id, to) {
  const all = orderedShots(shots);
  const me = all.find((s) => s.id === id);
  if (!me) return [];
  const lane = all.filter((s) => String(s.scene ?? 1) === String(me.scene ?? 1));
  const from = lane.indexOf(me);
  to = Math.max(0, Math.min(lane.length - 1, to));
  if (from === to) return [];
  lane.splice(from, 1); lane.splice(to, 0, me);
  const laneSet = new Set(lane);
  const merged = []; let li = 0;
  for (const s of all) merged.push(laneSet.has(s) ? lane[li++] : s);
  const out = [];
  merged.forEach((s, i) => { if (num(s.order) !== i + 1) out.push({ id: s.id, order: i + 1 }); });
  return out;
}

export function neighbour(layout, id, dir) {
  const cards = layout.cards;
  const me = cards.find((k) => k.id === id);
  if (!me) return cards[0]?.id || null;
  const i = cards.indexOf(me);
  if (dir === "left") return cards[Math.max(0, i - 1)].id;
  if (dir === "right") return cards[Math.min(cards.length - 1, i + 1)].id;
  const cx = me.x + me.w / 2;
  const cand = cards.filter((k) => (dir === "down" ? k.y > me.y : k.y < me.y));
  if (!cand.length) return id;
  const ty = dir === "down" ? Math.min(...cand.map((k) => k.y)) : Math.max(...cand.map((k) => k.y));
  return cand.filter((k) => k.y === ty).sort((a, b) => Math.abs(a.x + a.w / 2 - cx) - Math.abs(b.x + b.w / 2 - cx))[0].id;
}

export function filmSegments(shots, trackWidth, targetS = 0, gap = 2) {
  const list = orderedShots(shots);
  const total = list.reduce((a, s) => a + num(s.length_s), 0);
  const span = Math.max(total, num(targetS), 1);
  const px = Math.max(4, (trackWidth - gap * Math.max(0, list.length - 1)) / span);
  let x = 0, acc = 0, targetX = null;
  const tg = num(targetS);
  const segs = list.map((s) => {
    const len = num(s.length_s), w = Math.max(16, len * px);
    if (tg && targetX === null && acc + len >= tg) targetX = x + (tg - acc) * px;
    const seg = { id: s.id, x, w, len };
    x += w + gap; acc += len;
    return seg;
  });
  if (tg && targetX === null) targetX = x - gap + (tg - acc) * px;
  return { segs, px, total: Math.round(total * 100) / 100, targetX };
}

export function snapLength(v, min = 0.5, max = 60) {
  const lo = Math.max(0.1, num(min, 0.5)), hi = Math.max(lo, num(max, 60));
  return Math.round(Math.min(hi, Math.max(lo, num(v, lo))) * 10) / 10;
}

export function lintIndex(items) {
  const rank = { fail: 3, warn: 2, info: 1 };
  const map = {};
  for (const it of items || []) {
    for (const id of it.shots || []) {
      const m = (map[id] = map[id] || { count: 0, worst: "info", items: [] });
      m.items.push(it);
      if ((rank[it.severity] || 0) >= 2) m.count += 1;
      if ((rank[it.severity] || 0) > (rank[m.worst] || 0)) m.worst = it.severity;
    }
  }
  return map;
}

export function lintSummary(items) {
  const n = { fail: 0, warn: 0, info: 0 };
  for (const it of items || []) n[it.severity] = (n[it.severity] || 0) + 1;
  return n;
}
