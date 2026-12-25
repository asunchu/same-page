import { Component, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Excalidraw, convertToExcalidrawElements, getSceneVersion, CaptureUpdateAction } from '@excalidraw/excalidraw';
import '@excalidraw/excalidraw/index.css';
import './page.css';
const SCREEN = `${location.origin}/screen/`;
import { ours, linkId, page } from './layout.js';

const NAME = location.pathname.split('/').pop();
const API = `/api/${NAME}`;
const EMPTY = { title: '', view: '', stack: [''], levels: {}, cards: {}, links: [] };
const clip = (s) => (s.length > 60 ? s.slice(0, 59) + '…' : s);

// What the person drew, in words the agent can use.
function describe(el, all, board) {
  const near = () => {
    let best, dist = 1e9;
    for (const c of all) if (c.id.startsWith('c:') && !c.isDeleted) {
      const d = Math.hypot(c.x + c.width / 2 - el.x - el.width / 2, c.y + c.height / 2 - el.y - el.height / 2);
      if (d < dist) [best, dist] = [c, d];
    }
    return best && dist < 400 ? ` near “${board.cards[best.id.slice(2)]?.text}”` : '';
  };
  const inner = all.find((t) => t.containerId === el.id && !t.isDeleted)?.originalText;
  if (el.type === 'text') return `text “${clip(el.originalText ?? el.text)}”${near()}`;
  if (el.type === 'freedraw') return `a freehand mark${near()}`;
  return `${el.type}${inner ? ` saying “${clip(inner)}”` : ''}${near()}`;
}

// Show the whole level, clear of the toolbar at the top and the buttons at the bottom.
function fit(api, elements) {
  const { width, height } = api.getAppState(), top = 84, bottom = 64, side = 24;
  if (!width || !height) return;
  const x0 = Math.min(...elements.map((e) => e.x)), y0 = Math.min(...elements.map((e) => e.y));
  const x1 = Math.max(...elements.map((e) => e.x + e.width)), y1 = Math.max(...elements.map((e) => e.y + e.height));
  const zoom = Math.max(0.2, Math.min(1.2, (width - 2 * side) / (x1 - x0), (height - top - bottom) / (y1 - y0)));
  api.updateScene({ appState: { zoom: { value: zoom }, scrollX: width / zoom / 2 - (x0 + x1) / 2, scrollY: (top + (height - top - bottom) / 2) / zoom - (y0 + y1) / 2 }, captureUpdate: CaptureUpdateAction.NEVER });
}

function App() {
  const [data, setData] = useState({ count: 0, steps: [], waiting: 0 });
  const [api, setApi] = useState(null);
  const [at, setAt] = useState(null);            // null: now. Otherwise an index into steps.
  const [level, setLevel] = useState('');
  const [picked, setPicked] = useState(null);
  const [offline, setOffline] = useState(false);
  const [failed, setFailed] = useState('');
  const [dark, setDark] = useState(matchMedia('(prefers-color-scheme: dark)').matches);
  const base = useRef(null), timer = useRef(0), busy = useRef(false), shown = useRef(''), have = useRef(-1), seen = useRef(0);
  const [tick, setTick] = useState(0);
  // Text is measured when it is drawn, so the hand-drawn font must be here first.
  const start = useMemo(() => async (a) => {
    const here = () => [...document.fonts].some((f) => f.family.includes('Excalifont'));
    for (let i = 0; i < 40 && !here(); i++) await new Promise((r) => setTimeout(r, 50));
    await Promise.all(['Excalifont', 'Nunito'].map((f) => document.fonts.load(`18px ${f}`, 'Aa').catch(() => {})));
    setApi(a);
  }, []);
  const step = at === null ? data.steps.at(-1) : data.steps[at];
  const board = step?.board ?? EMPTY;
  const stack = board.stack, here = board.cards[level] ? level : board.view in board.cards ? stack[0] : board.view, root = stack.includes(here);

  useEffect(() => {
    const m = matchMedia('(prefers-color-scheme: dark)'), f = () => setDark(m.matches);
    m.addEventListener('change', f);
    return () => m.removeEventListener('change', f);
  }, []);

  useEffect(() => {
    let stop = false, waiting = 0;
    (async () => {
      while (!stop) {
        try {
          const d = await (await fetch(`${API}?have=${Math.max(0, have.current)}`)).json();
          setOffline(false);
          if (d.steps.length || d.count < have.current) {
            const fresh = have.current < 0 || d.count < have.current;
            have.current = d.count;
            const last = d.steps.at(-1);
            if (last?.who === 'agent') setLevel(last.board.view);
            if (fresh && !d.steps.length) have.current = -1;
            else setData((o) => ({ ...d, steps: fresh ? d.steps : [...o.steps, ...d.steps] }));
          } else if (d.waiting !== waiting) setData((o) => ({ ...o, waiting: d.waiting }));
          waiting = d.waiting;
        } catch { setOffline(true); }
        await new Promise((r) => setTimeout(r, 350));
      }
    })();
    return () => { stop = true; };
  }, []);

  // Draw the board. Wait while the person is in the middle of a change.
  useEffect(() => {
    if (!api) return;
    if (api.getAppState().isLoading || (busy.current && at === null)) { const t = setTimeout(() => setTick((n) => n + 1), 300); return () => clearTimeout(t); }
    const { shapes, yours, parts } = page(board, here, step?.touched);
    const made = convertToExcalidrawElements(shapes, { regenerateIds: false }).map((e) => {
      const level = e.id.match(/^d:(.*):screen$/)?.[1];   // the helper cannot make live frames, so turn the rectangle into one
      return level === undefined ? e : { ...e, type: 'embeddable', link: `${SCREEN}${NAME}/${level}`, customData: { level } };
    });
    const elements = [...made, ...yours];
    base.current = null;
    api.updateScene({ elements, captureUpdate: CaptureUpdateAction.NEVER });
    seen.current = getSceneVersion(api.getSceneElementsIncludingDeleted());   // our own drawing is not a change by the person
    base.current = { board, level: here, parts, live: at === null, cards: Object.fromEntries(made.filter((e) => e.id.startsWith('c:')).map((e) => [e.id, [e.x, e.y, e.width, e.height]])), yours: sign(elements.filter((e) => !mine(e, elements))) };
    const size = `${api.getAppState().width}x${api.getAppState().height}`;
    const key = `${size}|${here}|${at}|${step?.who === 'agent' ? step.n : shown.current.split('|')[3] ?? ''}`;
    if (key !== shown.current && elements.length) {
      shown.current = key;
      const part = parts[here];   // show the picture being discussed; the others are a scroll away
      fit(api, part ? elements.filter((e) => e.y >= part.top - 1 && e.y <= part.bottom + 1) : elements);
    }
  }, [api, step, here, at, tick]);

  useEffect(() => {
    const seen = new ResizeObserver(() => setTimeout(() => setTick((n) => n + 1), 150));
    seen.observe(document.querySelector('main'));
    return () => seen.disconnect();
  }, []);

  const save = async () => {
    const b = base.current;
    if (!b?.live) return;
    const all = api.getSceneElementsIncludingDeleted(), alive = all.filter((e) => !e.isDeleted), ids = new Set(alive.map((e) => e.id));
    const body = { level: b.level, moved: {}, texts: {}, removed: [], linked: [], unlinked: [], labels: [] };
    for (const [id, [x, y, w, h]] of Object.entries(b.cards)) {
      const key = id.slice(2), el = alive.find((e) => e.id === id), c = b.board.cards[key];
      if (!el) { body.removed.push(key); continue; }
      const size = Math.hypot(el.width - w, el.height - h) > 3, dy = b.parts[c.in].dy;
      if (size || Math.hypot(el.x - x, el.y - y) > 3) body.moved[key] = size || c.size ? [el.x, el.y - dy, el.width, el.height] : [el.x, el.y - dy];
      const text = alive.find((t) => t.containerId === id)?.originalText?.trim();
      if (text && text !== (c.note ? `${c.text}\n${c.note}` : c.text)) body.texts[key] = text;
    }
    b.board.links.forEach((l, i) => {
      if (b.board.levels[b.board.cards[l.from].in]?.form === 'sequence') return;
      const both = [l.from, l.to].every((k) => b.cards[`c:${k}`] && ids.has(`c:${k}`));
      if (both && !ids.has(linkId(l, i))) body.unlinked.push({ from: l.from, to: l.to });
      const said = alive.find((t) => t.containerId === linkId(l, i))?.originalText?.trim() ?? '';
      if (both && ids.has(linkId(l, i)) && said !== l.label) body.labels.push({ from: l.from, to: l.to, was: l.label, label: said });
    });
    const yours = alive.filter((e) => !mine(e, alive));
    for (const e of alive) if (joins(e)) body.linked.push({ from: e.startBinding.elementId.slice(2), to: e.endBinding.elementId.slice(2) });
    if (sign(yours) !== b.yours) {
      const keys = Object.keys(b.parts), home = (e) => keys.find((k) => e.y < b.parts[k].bottom + 75) ?? keys.at(-1) ?? b.level;
      body.yours = Object.fromEntries((keys.length ? keys : [b.level]).map((k) => [k, []]));
      for (const e of yours) {
        const k = home(e.containerId ? yours.find((o) => o.id === e.containerId) ?? e : e);
        body.yours[k].push({ ...e, y: e.y - (b.parts[k]?.dy ?? 0) });
      }
      body.summary = yours.filter((e) => !e.containerId).map((e) => describe(e, alive, b.board));
    }
    const changed = body.yours || body.removed.length || body.linked.length || body.unlinked.length || body.labels.length || Object.keys(body.moved).length || Object.keys(body.texts).length;
    if (!changed) return;
    const r = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!r.ok) throw Object.assign(new Error((await r.json()).error), { refused: true });
  };

  const onChange = (elements, state) => {
    const one = Object.keys(state.selectedElementIds).filter((k) => state.selectedElementIds[k]);
    const id = one.length === 1 && one[0].startsWith('c:') ? one[0].slice(2) : null;
    setPicked((p) => (p === id ? p : id));
    if (!base.current?.live) return;
    if (!inMiddle(state) && getSceneVersion(elements) === seen.current) return;
    busy.current = true;   // hold back redraws until this change is saved
    seen.current = getSceneVersion(elements);
    timer.current ||= setTimeout(settle, 300);   // a steady beat: later changes must never push the save back
  };
  const settle = async () => {
    const version = seen.current;
    if (!inMiddle(api.getAppState())) {
      try { await save(); setFailed(''); } catch (e) {
        if (!e.refused) { timer.current = setTimeout(settle, 1000); return; }   // the server is away: keep the change and try again
        setFailed(e.message);
      }
      if (version === seen.current) { busy.current = false; timer.current = 0; return; }
    }
    timer.current = setTimeout(settle, 300);
  };

  const trail = [];
  for (let k = here; board.cards[k]; k = board.cards[k].in) trail.unshift(k);
  const kids = picked && Object.values(board.cards).some((c) => c.in === picked);
  const max = data.steps.length - 1, now = at ?? max;
  const status = offline ? 'The board is not connected. It will reconnect by itself.'
    : failed ? `Your last change was not saved: ${failed}`
    : at !== null ? 'This is an earlier step. Move the slider to the end to continue.'
    : data.waiting ? `${data.waiting} of your changes ${data.waiting === 1 ? 'is' : 'are'} waiting for the agent's next turn.` : '';
  // Reload a screen only when its own HTML changed, so typing in it is not lost on other steps.
  const screen = (e) => <iframe title="Working mock-up" sandbox="allow-scripts allow-forms" className="screen" src={`${SCREEN}${NAME}/${e.customData?.level ?? ''}?n=${since(data.steps, now, e.customData?.level ?? '')}`} />;
  const ui = useMemo(() => ({ canvasActions: { loadScene: false, clearCanvas: false, saveToActiveFile: false, toggleTheme: false, changeViewBackgroundColor: false }, tools: { image: false } }), []);

  return (
    <div className={dark ? 'page dark' : 'page'}>
      <header>
        <nav aria-label="Levels">
          <button onClick={() => setLevel(stack[0])} aria-current={root}>{board.title || 'Same Page'}</button>
          {trail.map((k) => <button key={k} onClick={() => setLevel(k)} aria-current={k === here}>{board.cards[k].text}</button>)}
          {kids && <button className="go" onClick={() => setLevel(picked)}>Go inside “{board.cards[picked].text}”</button>}
        </nav>
        <h1 aria-live="polite">{step?.say ?? 'Start talking. The picture will grow here.'}</h1>
      </header>
      <main>
        <Excalidraw excalidrawAPI={start} onChange={onChange} validateEmbeddable={(link) => link.startsWith(SCREEN)} renderEmbeddable={screen} theme={dark ? 'dark' : 'light'} viewModeEnabled={at !== null} UIOptions={ui} aiEnabled={false} name={NAME}
          initialData={{ appState: { currentItemFontFamily: 5, viewBackgroundColor: '#ffffff' } }} />
      </main>
      <footer>
        <label htmlFor="replay">{data.steps.length ? `Step ${step.n}${at === null ? ', now' : ` of ${data.count}`}` : 'No steps yet'}</label>
        <input id="replay" type="range" min="0" max={Math.max(0, max)} value={Math.max(0, now)} disabled={max < 1}
          onChange={(e) => { const v = +e.target.value; setAt(v >= max ? null : v); setLevel(data.steps[v].board.view); }} aria-label="Replay how the idea grew" />
        <span role="status">{status}</span>
      </footer>
    </div>
  );
}

const since = (steps, now, level) => {
  const html = (i) => steps[i]?.board.levels[level]?.html;
  let i = now;
  while (i > 0 && html(i - 1) === html(now)) i--;
  return steps[i]?.n ?? 0;
};
const inMiddle = (s) => Boolean(s.editingTextElement || s.newElement || s.selectedElementsAreBeingDragged || s.resizingElement || s.multiElement);
const joins = (e) => !ours(e.id) && e.type === 'arrow' && e.startBinding?.elementId.startsWith('c:') && e.endBinding?.elementId.startsWith('c:') && e.startBinding.elementId !== e.endBinding.elementId;
const mine = (e, all) => ours(e.id) || (e.containerId && ours(e.containerId)) || joins(e) || (e.containerId && all.some((o) => o.id === e.containerId && joins(o)));
const sign = (list) => list.map((e) => `${e.id}:${Math.round(e.x)}:${Math.round(e.y)}:${Math.round(e.width)}:${Math.round(e.height)}:${e.angle}:${e.points?.length ?? 0}:${e.points?.at(-1) ?? ''}:${e.originalText ?? ''}:${e.strokeColor}:${e.backgroundColor}:${e.strokeWidth}:${e.strokeStyle}:${e.opacity}`).join('|');

// One broken picture must not leave an empty page.
class Safe extends Component {
  state = {};
  static getDerivedStateFromError(error) { return { error }; }
  render() { return this.state.error ? <p className="broken">This board could not be drawn: {this.state.error.message}. <button onClick={() => location.reload()}>Try again</button></p> : this.props.children; }
}
createRoot(document.getElementById('root')).render(<Safe><App /></Safe>);
