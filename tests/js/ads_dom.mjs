// A very small stand-in for a browser page, enough to draw AI Director Studio's pages under node --test.
// It has a tree of elements, the selectors the pages use, events that travel down and up as in a browser
// (capture, target, bubble; stopPropagation), and a window. It draws nothing and loads nothing.
// Not a test itself: tests import install() from here.

class Ev {
  constructor(type, init = {}) {
    Object.assign(this, { type, bubbles: !!init.bubbles, cancelable: !!init.cancelable, target: null, currentTarget: null, defaultPrevented: false,
      key: init.key, code: init.code, ctrlKey: !!init.ctrlKey, metaKey: !!init.metaKey, altKey: !!init.altKey, shiftKey: !!init.shiftKey });
    this._stop = false; this._now = false;
  }
  stopPropagation() { this._stop = true; }
  stopImmediatePropagation() { this._stop = true; this._now = true; }
  preventDefault() { this.defaultPrevented = true; }
}

class Target {
  constructor() { this._on = []; }
  addEventListener(type, fn, opts) {
    const capture = opts === true || !!(opts && opts.capture), once = !!(opts && opts.once);
    if (!this._on.some((l) => l.type === type && l.fn === fn && l.capture === capture)) this._on.push({ type, fn, capture, once });
  }
  removeEventListener(type, fn, opts) {
    const capture = opts === true || !!(opts && opts.capture);
    this._on = this._on.filter((l) => !(l.type === type && l.fn === fn && l.capture === capture));
  }
  _fire(e, phase) {  // phase: "capture" | "target" | "bubble"
    e.currentTarget = this;
    for (const l of [...this._on]) {
      if (l.type !== e.type || (phase === "capture" && !l.capture) || (phase === "bubble" && l.capture)) continue;
      if (l.once) this.removeEventListener(l.type, l.fn, l.capture);
      l.fn.call(this, e);
      if (e._now) return;
    }
    if (phase !== "capture" && typeof this["on" + e.type] === "function") this["on" + e.type](e);
  }
}

class Text {
  constructor(t) { this.nodeType = 3; this.textContent = String(t); this.parentNode = null; }
  remove() { if (this.parentNode) { this.parentNode.childNodes = this.parentNode.childNodes.filter((c) => c !== this); this.parentNode = null; } }
}

class El extends Target {
  constructor(doc, tag) {
    super();
    Object.assign(this, { nodeType: 1, ownerDocument: doc, tagName: String(tag).toUpperCase(), parentNode: null, childNodes: [], _attrs: new Map(),
      scrollTop: 0, scrollLeft: 0, scrollHeight: 0, clientHeight: 0, clientWidth: 0, scrollWidth: 0, selectionStart: null, selectionEnd: null, dataset: {} });
    const style = { setProperty(n, v) { style[n] = v; } };
    this.style = style;
    const self = this;
    this.classList = {
      add: (...c) => { const s = new Set(self.className.split(/\s+/).filter(Boolean)); c.forEach((x) => s.add(x)); self.className = [...s].join(" "); },
      remove: (...c) => { self.className = self.className.split(/\s+/).filter((x) => x && !c.includes(x)).join(" "); },
      contains: (c) => self.className.split(/\s+/).includes(c),
      toggle: (c, on) => { const has = self.classList.contains(c), want = on === undefined ? !has : !!on; if (want) self.classList.add(c); else self.classList.remove(c); return want; },
    };
  }
  // ---- attributes and the properties the pages read
  setAttribute(k, v) { this._attrs.set(k, String(v)); if (k.startsWith("data-")) this.dataset[k.slice(5)] = String(v); }
  getAttribute(k) { return this._attrs.has(k) ? this._attrs.get(k) : null; }
  hasAttribute(k) { return this._attrs.has(k); }
  removeAttribute(k) { this._attrs.delete(k); }
  get className() { return this.getAttribute("class") || ""; }
  set className(v) { this.setAttribute("class", v); }
  get id() { return this.getAttribute("id") || ""; }
  get type() { return this.getAttribute("type") || (this.tagName === "INPUT" ? "text" : this.tagName === "TEXTAREA" ? "textarea" : ""); }
  get defaultValue() { return this.tagName === "TEXTAREA" ? this.textContent : this.getAttribute("value") || ""; }
  get value() {
    if (this._value !== undefined) return this._value;
    if (this.tagName === "SELECT") { const o = this.querySelectorAll("option"); const s = o.find((x) => x.hasAttribute("selected")) || o[0]; return s ? s.getAttribute("value") : ""; }
    return this.defaultValue;
  }
  set value(v) { this._value = String(v); }
  get checked() { return this._checked !== undefined ? this._checked : this.hasAttribute("checked"); }
  set checked(v) { this._checked = !!v; }
  get disabled() { return this._disabled !== undefined ? this._disabled : this.hasAttribute("disabled"); }
  set disabled(v) { this._disabled = !!v; }
  get hidden() { return this._hidden !== undefined ? this._hidden : this.hasAttribute("hidden"); }
  set hidden(v) { this._hidden = !!v; }
  get isContentEditable() { return false; }
  set innerHTML(v) { this._html = String(v); }
  get innerHTML() { return this._html || ""; }
  // ---- the tree
  get children() { return this.childNodes.filter((n) => n.nodeType === 1); }
  get firstChild() { return this.childNodes[0] || null; }
  get firstElementChild() { return this.children[0] || null; }
  get parentElement() { return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null; }
  get isConnected() { for (let n = this; n; n = n.parentNode) if (n === this.ownerDocument.documentElement) return true; return false; }
  get textContent() { return this.childNodes.map((n) => n.textContent).join(""); }
  set textContent(v) { this.replaceChildren(...(String(v) === "" ? [] : [new Text(v)])); }
  _adopt(n) { const node = n && n.nodeType ? n : new Text(n); if (node.parentNode) node.remove(); node.parentNode = this; return node; }
  append(...nodes) { for (const n of nodes) this.childNodes.push(this._adopt(n)); }
  replaceChildren(...nodes) { for (const c of this.childNodes) c.parentNode = null; this.childNodes = []; this.append(...nodes); }
  remove() {
    if (!this.parentNode) return;
    if (this.ownerDocument.activeElement && (this === this.ownerDocument.activeElement || this.contains(this.ownerDocument.activeElement))) this.ownerDocument.activeElement = this.ownerDocument.body;
    this.parentNode.childNodes = this.parentNode.childNodes.filter((c) => c !== this); this.parentNode = null;
  }
  replaceWith(node) { const p = this.parentNode, i = p.childNodes.indexOf(this); const n = p._adopt(node); p.childNodes.splice(p.childNodes.indexOf(this), 1, n); this.parentNode = null; return i; }
  before(node) { const p = this.parentNode; const n = p._adopt(node); p.childNodes.splice(p.childNodes.indexOf(this), 0, n); }
  contains(n) { for (let x = n; x; x = x.parentNode) if (x === this) return true; return false; }
  closest(sel) { for (let n = this; n && n.nodeType === 1; n = n.parentNode) if (n.matches(sel)) return n; return null; }
  matches(sel) { return matchesAny(this, sel, null); }
  querySelectorAll(sel) { const out = []; const walk = (n) => { for (const c of n.children) { if (matchesAny(c, sel, this)) out.push(c); walk(c); } }; walk(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  // ---- what a person does
  focus() { if (this.isConnected) this.ownerDocument.activeElement = this; }
  blur() { if (this.ownerDocument.activeElement === this) { this.ownerDocument.activeElement = this.ownerDocument.body; this.dispatchEvent(new Ev("blur")); } }
  click() { if (!this.disabled) this.dispatchEvent(new Ev("click", { bubbles: true, cancelable: true })); }
  dispatchEvent(e) {
    e.target = this;
    const path = []; for (let n = this.parentNode; n; n = n.parentNode) path.push(n);
    const win = this.isConnected ? this.ownerDocument.defaultView : null, down = [...(win ? [win] : []), ...path.slice().reverse()];
    for (const n of down) { n._fire(e, "capture"); if (e._stop) return !e.defaultPrevented; }
    this._fire(e, "target");
    if (e._stop || !e.bubbles) return !e.defaultPrevented;
    for (const n of [...path, ...(win ? [win] : [])]) { n._fire(e, "bubble"); if (e._stop) break; }
    return !e.defaultPrevented;
  }
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
  scrollIntoView() {}
  setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; }
  setPointerCapture() {}
  play() { return Promise.resolve(); }
  pause() {}
}

// ---- selectors: tag, .class, [attr], [attr="value"], :scope, descendant and child combinators, lists with commas
function parse(sel) {
  // attribute tests are taken out first: their values can hold spaces and commas ([aria-label="A plan by the AI"])
  const attrs = [];
  const bare = sel.replace(/\[([^\]=~^$*]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]*)))?\]/g, (_, k, a, b, d) => { attrs.push([k.trim(), a ?? b ?? d]); return `${attrs.length - 1}`; });
  return bare.split(",").map((one) => {
    const parts = []; let comb = " ";
    for (const tok of one.trim().replace(/\s*>\s*/g, " > ").split(/\s+/)) {
      if (tok === ">") { comb = ">"; continue; }
      const c = { comb, tag: null, classes: [], attrs: [], scope: false };
      let rest = tok.replace(/(\d+)/g, (_, i) => { c.attrs.push(attrs[Number(i)]); return ""; });
      rest = rest.replace(/:scope/g, () => { c.scope = true; return ""; });
      rest = rest.replace(/\.([\w-]+)/g, (_, k) => { c.classes.push(k); return ""; });
      if (rest && rest !== "*") c.tag = rest.toUpperCase();
      parts.push(c); comb = " ";
    }
    return parts;
  });
}
function simple(el, c, scope) {
  if (c.scope) return el === scope;
  if (c.tag && el.tagName !== c.tag) return false;
  if (!c.classes.every((k) => el.classList.contains(k))) return false;
  return c.attrs.every(([k, v]) => (v === undefined ? el.hasAttribute(k) : el.getAttribute(k) === v));
}
function matchesFrom(el, parts, i, scope) {
  if (!el || el.nodeType !== 1 || !simple(el, parts[i], scope)) return false;
  if (i === 0) return true;
  if (parts[i].comb === ">") return matchesFrom(el.parentNode, parts, i - 1, scope);
  for (let p = el.parentNode; p && p.nodeType === 1; p = p.parentNode) if (matchesFrom(p, parts, i - 1, scope)) return true;
  return false;
}
const matchesAny = (el, sel, scope) => parse(sel).some((parts) => matchesFrom(el, parts, parts.length - 1, scope));

// Put a page in place of the browser's: globalThis.document, window, fetch and the few other names the pages use.
// `server(path, opts)` answers a request with the JSON the Studio's server would send (or throws for no answer at all).
export function install(server) {
  const win = new Target();
  const doc = { nodeType: 9, title: "", styleSheets: [], defaultView: win, _on: [], activeElement: null,
    createElement: (t) => new El(doc, t), createElementNS: (_, t) => new El(doc, t), createTextNode: (t) => new Text(t) };
  Object.setPrototypeOf(doc, Target.prototype);
  doc.documentElement = new El(doc, "html"); doc.documentElement.parentNode = doc;
  doc.head = new El(doc, "head"); doc.body = new El(doc, "body");
  doc.documentElement.append(doc.head, doc.body);
  doc.activeElement = doc.body;
  doc.querySelector = (s) => doc.documentElement.querySelector(s);
  doc.querySelectorAll = (s) => doc.documentElement.querySelectorAll(s);
  const calls = [];
  const fetch = async (url, opts = {}) => {
    const call = { method: (opts.method || "GET").toUpperCase(), path: String(url).split("?")[0], query: Object.fromEntries(new URLSearchParams(String(url).split("?")[1] || "")), body: opts.body ? JSON.parse(opts.body) : null };
    calls.push(call);
    const ans = await server(call);  // { status?, json } or a plain object
    const status = ans && ans.status ? ans.status : 200, json = ans && "json" in ans ? ans.json : ans;
    return { status, ok: status < 400, json: async () => json };
  };
  const store = new Map();
  Object.assign(win, { document: doc, innerWidth: 1440, innerHeight: 900, fetch, location: { href: "http://127.0.0.1/" },
    localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) } });
  // a timer of a second or more (a note that goes after five, the run watcher) never keeps a test from ending
  if (!globalThis.__adsTimers) {
    const st = globalThis.setTimeout, si = globalThis.setInterval;
    globalThis.__adsTimers = true;
    globalThis.setTimeout = (fn, ms, ...a) => { const t = st(fn, ms, ...a); if (ms >= 1000 && t.unref) t.unref(); return t; };
    globalThis.setInterval = (fn, ms, ...a) => { const t = si(fn, ms, ...a); if (t.unref) t.unref(); return t; };
  }
  Object.assign(globalThis, { window: win, document: doc, fetch, localStorage: win.localStorage, Event: Ev, KeyboardEvent: Ev,
    requestAnimationFrame: (fn) => setTimeout(fn, 0), cancelAnimationFrame: (id) => clearTimeout(id) });
  // in a browser the window is the global object: window.fetch and a bare fetch are one and the same
  Object.defineProperty(win, "fetch", { configurable: true, get: () => globalThis.fetch, set: (f) => { globalThis.fetch = f; } });
  return { window: win, document: doc, calls, Ev };
}

// What a test presses and reads.
export const texts = (el) => el.textContent.replace(/\s+/g, " ").trim();
export const buttons = (root) => root.querySelectorAll("button");
export function button(root, label) {
  const want = (b) => (typeof label === "string" ? texts(b) === label || b.getAttribute("aria-label") === label || b.getAttribute("title") === label : label.test(texts(b)));
  return buttons(root).find(want) || null;
}
export const tick = () => new Promise((r) => setTimeout(r, 0));
export async function settle(n = 6) { for (let i = 0; i < n; i++) await tick(); }
