// Turns one level of a board into Excalidraw element skeletons.
// Ids: "c:" card, "l:" link, "d:" decoration, "s:" agent sketch shape. Anything else belongs to the person.
const W = 220, H = 96, GX = 300, GY = 180;
const INK = '#1e1e1e', SOFT = '#868e96', NEW = '#4263eb';
const FILL = { idea: '#ffffff', problem: '#ffe3d9', question: '#fff3bf', decided: '#d3f9d8', choice: '#e5dbff', store: '#d0ebff', outside: '#f1f3f5' };
const MARK = { new: ['#2f9e44', '#d3f9d8', 'New'], changed: ['#e67700', '#fff3bf', 'Changed'], going: ['#e03131', '#ffe3e3', 'Going away'] };
const PLAIN = 6;   // Nunito, a clean font for systems and charts. The default is hand-drawn.
const BARS = ['#4263eb', '#e8590c', '#2f9e44', '#7048e8', '#0c8599'];
const EDGE = { problem: '#e8590c', question: '#e67700', decided: '#2f9e44', choice: '#7048e8', store: '#1971c2', outside: '#868e96' };

export const ours = (id) => /^[clds]:/.test(id);
export const linkId = (l, i) => `l:${l.from}:${l.to}:${i}`;

const label = (text, fontSize = 18, more) => ({ text, fontSize, strokeColor: INK, ...more });
const words = (id, x, y, text, fontSize = 16, color = SOFT) => ({ id, type: 'text', x, y, text, fontSize, strokeColor: color, locked: true });
// Break a heading into short lines, and move it up so its last line stays where it was.
const wrap = (text, chars) => text.split(' ').reduce((lines, w) => {
  if (lines.at(-1) && `${lines.at(-1)} ${w}`.length > chars) lines.push(w); else lines[lines.length - 1] = `${lines.at(-1)} ${w}`.trim();
  return lines;
}, ['']).join('\n');
const heading = (id, x, y, text, chars, size, color) => { const t = wrap(text, chars); return words(id, x, y - (t.split('\n').length - 1) * size * 1.25, t, size, color); };
const uniq = (list) => [...new Set(list)];

export function skeletons(board, level, touched = []) {
  const info = board.levels[level] ?? { form: 'map', shapes: [], yours: [] };
  const cards = Object.entries(board.cards).filter(([, c]) => c.in === level).map(([id, c]) => ({ id, ...c }));
  const links = board.links.filter((l) => cards.some((c) => c.id === l.from));
  const inside = (id) => Object.values(board.cards).filter((c) => c.in === id).length;
  const out = [], box = {};
  if (cards.every((c) => touched.includes(c.id))) touched = [];   // a first drawing is all new, so mark nothing

  const card = (c, x, y, w = W, h = H) => {
    if (c.pos) [x, y] = c.pos;
    if (c.size) [w, h] = c.size;
    const diamond = info.form === 'workflow' && c.kind === 'choice';
    if (diamond && !c.size) [w, h] = c.text.length > 22 ? [280, 176] : [W, 140];
    if (diamond && !c.pos && w > W) x -= (w - W) / 2;
    box[c.id] = { x, y, w, h };
    const n = inside(c.id), isNew = touched.includes(c.id), clean = info.form === 'architecture', mark = MARK[c.change];
    out.push({
      id: `c:${c.id}`, type: diamond ? 'diamond' : c.kind === 'store' ? 'ellipse' : 'rectangle', x, y, width: w, height: h,
      strokeColor: isNew && !mark ? NEW : mark?.[0] ?? EDGE[c.kind] ?? INK, strokeWidth: isNew ? 4 : n || mark ? 2 : 1, strokeStyle: c.kind === 'question' || c.change === 'going' ? 'dashed' : 'solid',
      backgroundColor: mark?.[1] ?? FILL[c.kind], fillStyle: 'solid', roughness: clean ? 0 : 1, opacity: c.change === 'going' ? 60 : 100, roundness: { type: diamond ? 2 : 3 },
      label: label(c.note ? `${c.text}\n${c.note}` : c.text, c.note || diamond ? 16 : 18, clean && { fontFamily: PLAIN }),
    });
    if (mark) out.push({ ...words(`d:m:${c.id}`, x + w - 8 * mark[2].length - 6, y - 21, mark[2], 14, mark[0]), fontFamily: PLAIN });
    if (n) out.push(words(`d:n:${c.id}`, x + 8, y + h + 4, `${n} inside`, 14));
  };

  // A straight line between two boxes, cut where it leaves each box.
  const join = (l, i) => {
    const a = box[l.from], b = box[l.to];
    if (!a || !b) return;
    const ca = [a.x + a.w / 2, a.y + a.h / 2], cb = [b.x + b.w / 2, b.y + b.h / 2];
    const edge = (o, c, dx, dy) => {
      const t = Math.min(dx ? (o.w / 2 + 6) / Math.abs(dx) : 9, dy ? (o.h / 2 + 6) / Math.abs(dy) : 9);
      return [c[0] + dx * t, c[1] + dy * t];
    };
    let dx = cb[0] - ca[0], dy = cb[1] - ca[1], start, end, points;
    const blocked = Object.entries(box).some(([id, o]) => id !== l.from && id !== l.to && [0.25, 0.4, 0.5, 0.6, 0.75].some((t) => {
      const x = ca[0] + dx * t, y = ca[1] + dy * t;
      return x > o.x && x < o.x + o.w && y > o.y && y < o.y + o.h;
    }));
    if (blocked) {
      // Go around: leave from the side, or from the bottom when the boxes share a row.
      const row = Math.abs(dy) < H;
      start = row ? [ca[0], a.y + a.h + 6] : [a.x - 6, ca[1]];
      end = row ? [cb[0], b.y + b.h + 6] : [b.x - 6, cb[1]];
      const bend = row ? [(end[0] - start[0]) / 2, 70] : [Math.min(0, end[0] - start[0]) - 60, (end[1] - start[1]) / 2];
      points = [[0, 0], bend, [end[0] - start[0], end[1] - start[1]]];
    } else if (links.some((o) => o.from === l.to && o.to === l.from)) {
      // Two-way links bend apart, so each arrow and label can be read.
      start = edge(a, ca, dx, dy); end = edge(b, cb, -dx, -dy);
      const far = Math.hypot(dx, dy) || 1, off = Math.abs(dy) > Math.abs(dx) ? 60 : 30;
      const [ex, ey] = [end[0] - start[0], end[1] - start[1]];
      points = [[0, 0], [ex / 2 - (dy / far) * off, ey / 2 + (dx / far) * off], [ex, ey]];
    } else {
      start = edge(a, ca, dx, dy); end = edge(b, cb, -dx, -dy);
      points = [[0, 0], [end[0] - start[0], end[1] - start[1]]];
    }
    out.push({
      id: linkId(l, i), type: 'arrow', x: start[0], y: start[1], points, strokeColor: INK, strokeWidth: 2, roughness: 0,
      width: Math.abs(end[0] - start[0]), height: Math.abs(end[1] - start[1]), endArrowhead: 'arrow', roundness: { type: 2 },
      start: { id: `c:${l.from}` }, end: { id: `c:${l.to}` }, ...(l.label && { label: label(l.label, 14) }),
    });
  };

  if (info.form === 'sketch') {
    for (const s of info.shapes) {
      const isNew = touched.includes(s.id), base = { id: `s:${s.id}`, type: s.type, x: s.x, y: s.y, strokeColor: isNew ? NEW : INK, strokeWidth: isNew ? 2 : 1, roughness: 1 };
      if (s.type === 'text') out.push({ ...base, text: s.text, fontSize: 18 });
      else if (s.type === 'line' || s.type === 'arrow') {
        const p = [(s.x2 ?? s.x + 100) - s.x, (s.y2 ?? s.y) - s.y];
        out.push({ ...base, points: [[0, 0], p], width: Math.abs(p[0]), height: Math.abs(p[1]), ...(s.text && { label: label(s.text, 14) }) });
      } else out.push({ ...base, width: s.w ?? 160, height: s.h ?? 80, backgroundColor: '#ffffff', fillStyle: 'solid', ...(s.text && { label: label(s.text) }) });
    }
    return out;
  }
  if (info.form === 'screen') {
    // The page fills this frame with the agent's sealed HTML.
    if (info.html) out.push({ id: `d:screen`, type: 'rectangle', x: 0, y: 0, width: 420, height: 620, strokeColor: SOFT, backgroundColor: '#ffffff', fillStyle: 'solid', roughness: 0, roundness: { type: 3 } });
    return out;
  }
  if (info.form === 'chart') {
    const series = uniq(cards.map((c) => c.lane)), values = cards.map((c) => c.value ?? 0);
    const low = Math.min(0, ...values), high = Math.max(0, ...values), scale = 480 / (high - low || 1), zero = 230 - low * scale;
    if (series.length > 1) series.forEach((name, i) => out.push({ ...words(`d:key${i}`, 230 + i * 150, -34, `■ ${name}`, 16, BARS[i % BARS.length]), fontFamily: PLAIN }));
    cards.forEach((c, i) => {
      const y = i * 46, w = Math.max(2, Math.abs(c.value ?? 0) * scale), mark = MARK[c.change];
      out.push({ ...words(`d:name${i}`, 0, y + 6, c.text.length > 26 ? c.text.slice(0, 25) + '…' : c.text, 16, INK), fontFamily: PLAIN });
      out.push({ id: `d:bar${i}`, type: 'rectangle', x: c.value < 0 ? zero - w : zero, y, width: w, height: 32, strokeColor: 'transparent', backgroundColor: mark?.[0] ?? BARS[series.indexOf(c.lane) % BARS.length], fillStyle: 'solid', roughness: 0, locked: true, opacity: touched.length && !touched.includes(c.id) ? 60 : 100 });
      out.push({ ...words(`d:amount${i}`, (c.value < 0 ? zero : zero + w) + 10, y + 6, c.note || (c.value ?? 0).toLocaleString(), 16, INK), fontFamily: PLAIN });
    });
    return out;
  }
  if (info.form === 'compare') {
    const options = uniq(cards.map((c) => c.lane)), rows = uniq(cards.map((c) => c.row));
    options.forEach((o, i) => out.push(heading(`d:o${i}`, 170 + i * (W + 24), 6, o, 22, 20, INK)));
    rows.forEach((r, i) => out.push(words(`d:r${i}`, 0, 50 + i * 120 + 24, wrap(r, 17), 16)));
    const used = {};
    for (const c of cards) {
      const x = 170 + options.indexOf(c.lane) * (W + 24), y = 50 + rows.indexOf(c.row) * 120, k = `${x},${y}`;
      const n = (used[k] = (used[k] ?? 0) + 1) - 1;
      card(c, x + n * 14, y + n * 14);
    }
  } else if (info.form === 'architecture') {
    const lanes = uniq(cards.map((c) => c.lane));
    const widest = Math.max(1, ...lanes.map((l) => cards.filter((c) => c.lane === l).length));
    lanes.forEach((lane, i) => {
      const y = i * (GY + 20), mine = cards.filter((c) => c.lane === lane);
      out.push({ id: `d:band${i}`, type: 'rectangle', x: -20, y: y - 42, width: widest * GX, height: H + 66, strokeColor: '#ced4da', backgroundColor: '#f8f9fa', fillStyle: 'solid', strokeWidth: 1, roughness: 0, locked: true });
      if (lane) out.push({ ...words(`d:lane${i}`, -8, y - 34, lane, 14), fontFamily: PLAIN });
      mine.forEach((c, k) => card(c, 10 + k * GX, y));
    });
  } else if (info.form === 'timeline') {
    out.push({ id: 'd:line', type: 'line', x: 0, y: 44, points: [[0, 0], [Math.max(1, cards.length) * (W + 30), 0]], width: cards.length * (W + 30), height: 0, strokeColor: SOFT, strokeWidth: 2, locked: true });
    cards.forEach((c, i) => {
      if (c.lane && c.lane !== cards[i - 1]?.lane) out.push(heading(`d:when${i}`, i * (W + 30), 10, c.lane, 23, 18, INK));
      card(c, i * (W + 30), 72);
    });
  } else if (info.form === 'sequence') {
    cards.forEach((c, i) => card(c, i * GX, 0, W, 70));
    const bottom = 130 + links.length * 64;
    cards.forEach((c, i) => { const b = box[c.id]; out.push({ id: `d:life${i}`, type: 'line', x: b.x + b.w / 2, y: b.y + b.h, points: [[0, 0], [0, bottom - b.y - b.h]], width: 0, height: bottom - b.y - b.h, strokeColor: '#adb5bd', strokeStyle: 'dashed', strokeWidth: 1, locked: true }); });
    links.forEach((l, i) => {
      const a = box[l.from], b = box[l.to], y = 120 + i * 64, x = a.x + a.w / 2, self = l.from === l.to;
      const dx = b.x + b.w / 2 - x, points = self ? [[0, 0], [50, 0], [50, 26], [4, 26]] : [[0, 0], [dx - Math.sign(dx) * 4, 0]];
      out.push({ id: linkId(l, board.links.indexOf(l)), type: 'arrow', x, y, points, width: self ? 50 : Math.abs(dx), height: self ? 26 : 0, strokeColor: INK, strokeWidth: 2, roughness: 0, endArrowhead: 'arrow', locked: true });
      if (l.label) out.push(words(`d:msg${i}`, (self ? x + 58 : Math.min(x, x + dx) + 12), y - (self ? -2 : 24), `${i + 1}. ${l.label}`, 15, INK));
    });
    return out;
  } else for (const c of cards) card(c, (c.at?.[0] ?? 0) * GX, (c.at?.[1] ?? 0) * (info.form === 'workflow' ? 214 : GY));
  board.links.forEach((l, i) => links.includes(l) && join(l, i));
  return out;
}

const GAP = 150;
const bounds = (e) => {
  const ys = (e.points ?? [[0, 0], [0, e.height ?? (e.fontSize ?? 16) * 1.3]]).map((p) => e.y + p[1]);
  return [Math.min(...ys), Math.max(...ys)];
};

// Everything on one page: the inside of a card, or the pictures stacked with the newest on top.
// "parts" says where each picture sits, so changes can be saved relative to it.
export function page(board, level, touched) {
  const stack = board.stack ?? [''], ids = stack.includes(level) ? stack : [level];
  const shapes = [], yours = [], parts = {};
  let y = 0;
  for (const id of ids) {
    const info = board.levels[id], made = skeletons(board, id, touched), marks = info?.yours ?? [];
    if (!made.length && !marks.length) continue;
    const all = [...made, ...marks].map(bounds), top = Math.min(...all.map((b) => b[0])), bottom = Math.max(...all.map((b) => b[1]));
    const head = ids.length > 1 && info?.title ? 44 : 0, dy = y + head - top;
    if (head) shapes.push(words(`d:title:${id}`, 0, y, info.title, 24, INK));
    for (const e of made) shapes.push({ ...e, id: e.id.startsWith('d:') ? `d:${id}:${e.id.slice(2)}` : e.id, y: e.y + dy });
    for (const e of marks) yours.push({ ...e, y: e.y + dy });
    parts[id] = { dy, top: y, bottom: bottom + dy };
    y = bottom + dy + GAP;
  }
  return { shapes, yours, parts };
}
