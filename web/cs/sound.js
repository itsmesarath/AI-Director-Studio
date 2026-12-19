// v4 Voice, Dialogue and Sound views. Every take, clip or mix starts only from a button + confirm dialog.
// Voices are designed from a description in this app; there is no way to upload or record a voice.
import { iconEl } from "./icons.js";
import * as L from "./sound_logic.js";

const VOICE_ENGINES = [{ value: "voxcpm", label: "VoxCPM2 (Hindi, English)" }, { value: "omnivoice", label: "OmniVoice (Sanskrit, exact length)" },
  { value: "indic_parler", label: "Indic Parler-TTS (native Sanskrit)" }, { value: "elevenlabs", label: "ElevenLabs (cloud, credits)" }];
const SFX_ENGINES = [{ value: "moss_sfx", label: "MOSS-SoundEffect v2" }, { value: "sa3_sfx", label: "Stable Audio 3 Small SFX" }, { value: "elevenlabs_sfx", label: "ElevenLabs SFX (credits)" }];

function sel(h, obj, key, list, after) {
  const el = h("select", {}, list.map((o) => h("option", { value: o.value }, o.label)));
  el.value = obj[key] ?? list[0].value;
  el.addEventListener("change", () => { obj[key] = el.value; after && after(el.value); });
  return el;
}
export async function engines(ctx, force) {
  const { S } = ctx;
  if (!S.cache.audioEng || force) {
    const j = await ctx.GET(`/cs/api/audio/engines?name=${encodeURIComponent(S.name || "")}`);
    S.cache.audioEng = j.ok ? j : { engines: {}, status: {}, elevenlabs: {} };
  }
  return S.cache.audioEng;
}
export function badge(h, eng) {
  if (!eng) return null;
  const b = L.badgeOf(eng);
  return h("span", { cls: "csx-pill " + b.cls, title: eng.licence + (eng.note ? " · " + eng.note : "") }, `${eng.licence} · ${b.text}`);
}
function player(ctx, path) {
  return path ? ctx.h("audio", { controls: true, preload: "none", src: ctx.fileSrc(path), cls: "csx-audio" }) : null;
}
function busyGuard(ctx) {
  return ctx.GET("/cs/api/queue_state").then((q) => {
    if (q.ok && !q.idle) { ctx.toast("ComfyUI is rendering. Make audio when it has finished.", "warn", 6000); return false; }
    return true;
  });
}
// ElevenLabs: an estimate, then one explicit "Spend" click. Returns the body fields or null.
async function spend(ctx, kind, text, seconds) {
  const p = ctx.S.p;
  if (!p.audio?.elevenlabs?.enabled) { ctx.toast("ElevenLabs is off. Turn it on in Sound first.", "warn"); return null; }
  const j = await ctx.POST("/cs/api/audio/eleven/estimate", { name: ctx.S.name, project: p, kind, text, seconds });
  if (!j.ok) { ctx.toast(j.error, "fail"); return null; }
  if (!j.key_present) { ctx.toast("No ELEVENLABS_API_KEY in ComfyUI's environment.", "warn"); return null; }
  const ok = await ctx.confirmBox("Spend ElevenLabs credits", `This run uses about ${j.credits} credits (${j.basis}).\nCheck your plan page for the exact rate.\nNothing is sent until you click Spend.`, `Spend ${j.credits} credits`, true);
  return ok ? { confirm: "SPEND", approved_credits: j.credits } : null;
}

// ---------------------------------------------------------------- Cast: voice lock panel
export function voicePanel(ctx, c) {
  const { h } = ctx;
  if (!c.voice) c.voice = L.newVoice(); // loaded cards already have it (server migrate); new cards are made with it
  const v = c.voice;
  const ro = !!v.locked;
  const probs = h("div", { cls: "csx-dim" });
  const showProbs = () => { const pr = L.lockProblems(c); probs.textContent = v.locked ? "" : pr.join(" "); };
  showProbs();
  const tick = h("input", { type: "checkbox", checked: !!v.synthetic, disabled: ro, "aria-label": "Designed voice, not a real person" });
  tick.addEventListener("change", () => { v.synthetic = tick.checked; ctx.dirty(); showProbs(); });
  const make = h("button", { cls: "csx-primary", disabled: ro, onclick: async () => {
    const pr = L.voiceProblems(c);
    if (pr.length) return ctx.toast(pr.join(" "), "warn", 7000);
    if (v.engine === "elevenlabs") return ctx.toast("ElevenLabs voices come from your own ElevenLabs Voice Design. Paste its voice id.", "info", 7000);
    if (!(await busyGuard(ctx))) return;
    if (!(await ctx.confirmBox("Make voice sample", `Design a voice for ${c.name || c.id} with ${v.engine}, seed ${v.seed}.\nDescription: ${v.description}\nRuns on the local GPU for about a minute. Nothing else runs.`, "Make voice"))) return;
    ctx.toast("Making the voice sample…", "info", 3000);
    const j = await ctx.serverAction("/cs/api/audio/voice/sample", { cast: c.id, confirm: "GENERATE" });
    if (j.ok) ctx.toast(`Voice sample ready (${j.seconds ?? "?"} s). Listen, then lock it.`, "pass");
  } }, iconEl("audio-lines"), v.sample ? "Make a new sample" : "Make voice sample");
  const lock = h("button", { onclick: async () => {
    if (v.locked) {
      const t = await ctx.promptBox("Unlock voice", "Every take uses this voice. Type UNLOCK to change it deliberately:");
      if (t !== "UNLOCK") return ctx.toast("still locked");
      await ctx.serverAction("/cs/api/audio/voice/lock", { cast: c.id, lock: false });
    } else {
      const pr = L.lockProblems(c);
      if (pr.length) return ctx.toast(pr.join(" "), "warn", 7000);
      const j = await ctx.serverAction("/cs/api/audio/voice/lock", { cast: c.id, lock: true });
      if (j.ok) ctx.toast("Voice locked. Every line now uses it.", "pass");
    }
  } }, v.locked ? "🔒 Unlock voice…" : "Lock voice");
  return h("div", { cls: "csx-voice" },
    h("div", { cls: "csx-row" }, h("h4", {}, "Voice"), v.locked ? h("span", { cls: "csx-pill csx-pass" }, "🔒 voice locked " + String(v.locked_on || "").slice(0, 10)) : h("span", { cls: "csx-pill csx-warn" }, "voice not locked")),
    h("div", { cls: "csx-row" },
      ctx.field("Engine", ro ? ctx.inp(v, "engine", { readonly: true }) : sel(h, v, "engine", VOICE_ENGINES, () => { ctx.dirty(); ctx.render(); })),
      ctx.field("Language", ro ? ctx.inp(v, "language", { readonly: true }) : sel(h, v, "language", L.LANGS, () => ctx.dirty())),
      ctx.field("Seed", ctx.inp(v, "seed", { type: "number", step: 1, readonly: ro })),
      ctx.field("Pace", ctx.inp(v, "pace", { type: "number", step: 0.05, readonly: ro }))),
    v.engine === "elevenlabs" ? ctx.field("ElevenLabs voice id (one you designed in ElevenLabs)", ctx.inp(v, "eleven_voice_id", { readonly: ro }), true)
      : ctx.field("Voice description (age, pitch, texture, pace, mood)", ctx.inp(v, "description", { type: "textarea", rows: 2, readonly: ro, placeholder: "A warm young man, low steady pitch, slightly husky, calm and kind, unhurried", after: showProbs }), true),
    ctx.field("Sample line (what the sample says)", ctx.inp(v, "sample_text", { readonly: ro, placeholder: "Leave empty for a short line in the voice's language" }), true),
    h("label", { cls: "csx-row csx-attest" }, tick, h("span", {}, h("b", {}, "Designed voice, not a real person."), " I am not copying anyone's real voice. Only voices made here can be locked; uploads are not possible.")),
    v.sample ? h("div", { cls: "csx-row" }, player(ctx, v.sample), h("span", { cls: "csx-dim" }, `${v.engine} · seed ${v.seed}`)) : null,
    h("div", { cls: "csx-row" }, make, lock), probs);
}

// ---------------------------------------------------------------- Dialogue step
function fitPill(h, f) {
  const t = { none: ["", ""], fits: ["csx-pass", `fits: ${f.need} s of ${f.planned} s`], long: ["csx-warn", `needs ${f.need} s, shot is ${f.planned} s`],
    split: ["csx-fail", `needs ${f.need} s: split across shots`], slack: ["csx-info", `${(f.planned - f.need).toFixed(1)} s without speech`] }[f.kind];
  return t[1] ? h("span", { cls: "csx-pill " + t[0] }, t[1]) : null;
}
function takeRow(ctx, target, o, ids, t) {
  const { h } = ctx;
  const g = t.check?.grades || {};
  return h("div", { cls: "csx-take" + (o.take === t.id ? " csx-chosen" : "") },
    h("label", { cls: "csx-row" }, h("input", { type: "radio", name: `${target}-${JSON.stringify(ids)}`, checked: o.take === t.id, onchange: () => ctx.serverAction("/cs/api/audio/choose", { target, ...ids, take: t.id }) }),
      h("b", {}, t.id), h("span", { cls: "csx-dim" }, `${t.engine || ""} · ${t.seconds ?? "?"} s${t.fit_s ? ` · fitted to ${t.fit_s} s` : ""}${t.status && t.status !== "made" ? " · " + t.status : ""}`)),
    t.path ? player(ctx, t.path) : null,
    t.check ? h("span", { cls: "csx-dim" }, ["words", "voice", "loudness", "peak"].filter((k) => g[k]).map((k) => `${k} ${g[k]}`).join(" · ") + (t.check.heard ? ` · heard: “${t.check.heard}”` : "")) : null);
}
export function renderDialogue(body, ctx) {
  const { h, S } = ctx;
  const p = S.p;
  p.audio = p.audio || {}; p.audio.pronunciation = p.audio.pronunciation || [];
  const shots = (p.shots || []).filter((s) => (s.dialogue || []).some((d) => d && String(d.line || "").trim()));
  const todo = L.linesTodo(p).length;
  body.append(h("div", { cls: "csx-panel" },
    h("h3", {}, "Dialogue"),
    h("div", { cls: "csx-dim" }, shots.length ? `${shots.length} shots with lines · ${todo} line${todo === 1 ? "" : "s"} without a take. Lines use the speaker's locked voice. Each take starts from its own button.` : "No lines yet. Add dialogue to a shot in Plan shots."),
    pronunciationPanel(ctx)));
  for (const s of shots) {
    const f = L.fitState(p, s);
    const box = h("div", { cls: "csx-panel" },
      h("div", { cls: "csx-row" }, h("h4", {}, `${s.id}`), h("span", { cls: "csx-dim" }, s.title || ""), h("span", { cls: "csx-spacer" }), fitPill(h, f),
        h("span", { cls: "csx-dim" }, L.AUDIO_MODES.find((m) => m.value === (s.audio_mode || "ambience"))?.label || "")));
    if (f.kind === "long") box.append(h("div", { cls: "csx-hint" }, `Lengthen the shot to ${Math.ceil(f.need * 2) / 2} s, cut words, or use Fit to shot (OmniVoice speeds the line to ${f.planned} s).`));
    if (f.kind === "split") box.append(h("div", { cls: "csx-hint" }, "More than one 15 s shot of speech. Split the lines across two shots."));
    (s.dialogue || []).forEach((d, i) => {
      if (!d || !String(d.line || "").trim()) return;
      const dTakes = d.takes || [];
      const card = L.cardOf(p, d.speaker);
      const v = card?.voice || {};
      const est = L.lineSeconds(p, d);
      const ids = { shot: s.id, index: i };
      const make = async (fit) => {
        if (!card) return ctx.toast(`${d.speaker} is not in Cast`, "warn");
        if (!v.locked) return ctx.toast(`Lock ${card.name || card.id}'s voice in Cast first`, "warn");
        const eng = fit ? "omnivoice" : v.engine;
        let extra = { confirm: "GENERATE" };
        if (eng === "elevenlabs") { extra = await spend(ctx, "tts", d.line); if (!extra) return; }
        else {
          if (!(await busyGuard(ctx))) return;
          if (!(await ctx.confirmBox("Make take", `${s.id} line ${i + 1}, ${card.name || card.id} (${eng}${fit ? `, fitted to ${fit} s` : ""}):\n“${d.line}”\nRuns on the local GPU. Nothing else runs.`, "Make take"))) return;
        }
        ctx.toast("Making the take…", "info", 2500);
        const j = await ctx.serverAction("/cs/api/audio/line", { ...ids, fit_s: fit || undefined, ...extra });
        if (j.ok) ctx.toast(`Take ${j.take.id}: ${j.take.seconds} s`, "pass");
      };
      const fitTo = Math.max(0.8, (Number(s.length_s) || f.planned || 5) - L.LEAD_S - L.TAIL_S - ((s.dialogue || []).length > 1 ? 0.3 : 0));
      box.append(h("div", { cls: "csx-line" },
        h("div", { cls: "csx-row" }, h("b", {}, d.speaker || "?"), v.locked ? h("span", { cls: "csx-pill csx-pass" }, "🔒 voice") : h("span", { cls: "csx-pill csx-warn" }, "no voice lock"),
          h("span", { cls: "csx-dim" }, `${est.s} s ${est.src === "take" ? "(measured)" : "(estimate)"}`)),
        ctx.field("Line", ctx.inp(d, "line", { type: "textarea", rows: 2 }), true),
        h("div", { cls: "csx-row" },
          ctx.field("Language", sel(h, d, "lang", [{ value: "", label: "Voice default" }, ...L.LANGS], () => ctx.dirty())),
          ctx.field("Delivery (plain words)", ctx.inp(d, "emotion", { placeholder: "softly, amazed" })),
          ctx.field("Starts at (s, empty = auto)", ctx.inp(d, "at_s", { type: "number", step: 0.1 }))),
        h("div", { cls: "csx-row" },
          h("button", { cls: "csx-primary", onclick: () => make(null) }, iconEl("audio-lines"), "Make take"),
          h("button", { title: "OmniVoice: same locked voice, exact length", onclick: () => make(Math.round(fitTo * 10) / 10) }, `Fit to shot (${fitTo.toFixed(1)} s)`),
          d.take ? h("button", { onclick: async () => { if (!(await busyGuard(ctx))) return; const j = await ctx.serverAction("/cs/api/audio/check", { ...ids }); if (j.ok) ctx.toast(`Check: ${j.check.grades.overall}`, j.check.grades.overall === "pass" ? "pass" : "warn"); } }, iconEl("clipboard-check"), "Check take") : null),
        dTakes.length ? h("div", { cls: "csx-takes" }, dTakes.slice().reverse().map((t) => takeRow(ctx, "line", d, ids, t))) : null));
    });
    body.append(box);
  }
}
function pronunciationPanel(ctx) {
  const { h, S } = ctx;
  const list = S.p.audio.pronunciation;
  const tb = h("tbody", {}, list.map((e, i) => h("tr", {},
    h("td", {}, ctx.inp(e, "term", { placeholder: "Hanuman" })), h("td", {}, ctx.inp(e, "say", { placeholder: "Hanu-maan" })),
    h("td", {}, ctx.inp(e, "iast", { placeholder: "Hanumān" })), h("td", {}, sel(h, e, "lang", [{ value: "", label: "Any" }, ...L.LANGS], () => ctx.dirty())),
    h("td", {}, h("button", { cls: "csx-ghost", onclick: () => { list.splice(i, 1); ctx.dirty(); ctx.render(); } }, "Remove")))));
  const out = h("div", { cls: "csx-dim" });
  const test = h("input", { type: "text", placeholder: "Type a line to hear how it will be read" });
  return h("details", { cls: "csx-pron", open: list.length > 0 },
    h("summary", {}, `Pronunciation (${list.length})`),
    h("div", { cls: "csx-dim" }, "Words the voices must say a set way. 'Say as' replaces the word before the voice reads it; IAST is for your reference."),
    h("table", { cls: "csx-table" }, h("thead", {}, h("tr", {}, ["Word", "Say as", "IAST", "Language", ""].map((x) => h("th", {}, x)))), tb),
    h("div", { cls: "csx-row" }, h("button", { onclick: () => { list.push({ term: "", say: "", iast: "", lang: "" }); ctx.dirty(); ctx.render(); } }, "+ word"),
      test, h("button", { onclick: async () => { const j = await ctx.POST("/cs/api/audio/pronounce", { name: S.name, project: S.p, text: test.value }); out.textContent = j.ok ? `Reads: ${j.text}${j.applied.length ? ` (changed ${j.applied.join(", ")})` : ""}` : j.error; } }, "Preview")),
    out);
}

// ---------------------------------------------------------------- Sound step
export function renderSound(body, ctx) {
  const { h, S } = ctx;
  const p = S.p;
  p.audio = p.audio || {}; p.audio.music_cues = p.audio.music_cues || [];
  p.audio.mix = p.audio.mix || { dialogue_db: 0, music_db: -6, sfx_db: -3, duck: true, target_lufs: -14, true_peak: -1.5 };
  p.audio.elevenlabs = p.audio.elevenlabs || { enabled: false, model: "eleven_multilingual_v2", credits_per_char: 1, sfx_credits_per_s: 40 };
  const shots = p.shots || [];
  const shotOpts = shots.map((s) => ({ value: s.id, label: `${s.id} ${s.title || ""}`.trim() }));
  const engBox = h("div", { cls: "csx-panel" }, h("h3", {}, "Engines and licences"), h("div", { cls: "csx-dim" }, "Checking…"));
  engines(ctx).then((E) => {
    engBox.lastChild.remove();
    engBox.append(h("table", { cls: "csx-table csx-engines" }, h("tbody", {}, Object.entries(E.engines || {}).map(([id, e]) => {
      const st = (E.status || {})[id] || {};
      return h("tr", {}, h("td", {}, h("b", {}, e.label)), h("td", { cls: "csx-dim" }, e.kind), h("td", {}, badge(h, e)),
        h("td", { cls: st.ready ? "csx-pass" : "csx-warn" }, st.ready ? "ready" : (st.why || "not ready")));
    }))));
  });
  // music cues
  const cues = h("div", { cls: "csx-panel" }, h("div", { cls: "csx-row" }, h("h3", {}, "Music"), h("span", { cls: "csx-spacer" }),
    h("button", { onclick: () => { p.audio.music_cues.push({ id: L.nextCueId(p), kind: "score", from_shot: shots[0]?.id || "", to_shot: shots[shots.length - 1]?.id || "", tags: "", lyrics: "", language: "en", bpm: 80, keyscale: "D minor", timesignature: "4", seed: 1, takes: [], take: "", gain_db: 0, fade_s: 1.5 }); ctx.dirty(); ctx.render(); } }, "+ music cue")),
    h("div", { cls: "csx-dim" }, "ACE-Step 1.5 runs in ComfyUI's queue. Music sits under the dialogue and dips while someone speaks."));
  for (const c of p.audio.music_cues) {
    const cTakes = c.takes || [];
    const sp = L.cueSpan(p, c);
    cues.append(h("div", { cls: "csx-cue" },
      h("div", { cls: "csx-row" }, h("b", {}, c.id), sel(h, c, "kind", [{ value: "score", label: "Score (no words)" }, { value: "song", label: "Song (lyrics)" }], () => { ctx.dirty(); ctx.render(); }),
        ctx.field("From", sel(h, c, "from_shot", shotOpts, () => { ctx.dirty(); ctx.render(); })), ctx.field("To", sel(h, c, "to_shot", shotOpts, () => { ctx.dirty(); ctx.render(); })),
        h("span", { cls: "csx-dim" }, sp ? `${sp.seconds} s over ${sp.shots.length} shot${sp.shots.length === 1 ? "" : "s"}` : "pick shots")),
      ctx.field("Style (instruments, mood, tempo words)", ctx.inp(c, "tags", { placeholder: "soft bansuri over tanpura drone, gentle tabla, devotional, calm" }), true),
      c.kind === "song" ? ctx.field("Lyrics ([verse], [chorus] tags)", ctx.inp(c, "lyrics", { type: "textarea", rows: 4 }), true) : null,
      h("div", { cls: "csx-row" }, ctx.field("BPM", ctx.inp(c, "bpm", { type: "number", step: 1 })), ctx.field("Key", ctx.inp(c, "keyscale")),
        ctx.field("Language", sel(h, c, "language", [...L.LANGS, { value: "unknown", label: "Other" }], () => ctx.dirty())), ctx.field("Seed", ctx.inp(c, "seed", { type: "number", step: 1 })),
        ctx.field("Level (dB)", ctx.inp(c, "gain_db", { type: "number", step: 0.5 }))),
      h("div", { cls: "csx-row" },
        h("button", { onclick: async () => { const j = await ctx.serverAction("/cs/api/audio/music/graph", { cue: c.id, validate: true }); if (j.ok) ctx.toast(j.validation?.valid ? `Graph is valid: ${j.seconds} s of music` : "Graph problem: " + JSON.stringify(j.validation?.node_errors || j.validation?.error).slice(0, 300), j.validation?.valid ? "pass" : "warn", 8000); } }, "Check graph"),
        h("button", { cls: "csx-primary", onclick: async () => { if (!(await ctx.confirmBox("Queue music", `ACE-Step 1.5, cue ${c.id}, about ${sp ? Math.ceil(sp.seconds + 1) : "?"} s.\nOne run on the local GPU through ComfyUI's queue. No retries.`, "Queue music"))) return; const j = await ctx.serverAction("/cs/api/audio/music/queue", { cue: c.id, confirm: "QUEUE" }); if (j.ok) ctx.toast("Queued. Click Refresh when it has finished.", "pass"); } }, iconEl("play"), "Queue music"),
        h("button", { onclick: () => ctx.serverAction("/cs/api/audio/refresh", {}) }, "Refresh"),
        h("button", { cls: "csx-ghost", onclick: () => { p.audio.music_cues = p.audio.music_cues.filter((x) => x !== c); ctx.dirty(); ctx.render(); } }, "Remove")),
      cTakes.length ? h("div", { cls: "csx-takes" }, cTakes.slice().reverse().map((t) => takeRow(ctx, "cue", c, { cue: c.id }, t))) : null));
  }
  // effects
  const fx = h("div", { cls: "csx-panel" }, h("h3", {}, "Effects and ambience"),
    h("div", { cls: "csx-dim" }, "One line per sound. A bed loops under the whole shot (wind, cave drip); a hit plays once at its time."));
  for (const s of shots) {
    const sfxList = s.sfx || [];
    const add = h("button", { cls: "csx-ghost", onclick: () => { (s.sfx = s.sfx || []).push({ id: L.nextSfxId(s), prompt: "", at_s: 0, seconds: 3, bed: false, engine: "", takes: [], take: "", gain_db: 0 }); ctx.dirty(); ctx.render(); } }, "+ sound");
    const row = h("div", { cls: "csx-fxshot" }, h("div", { cls: "csx-row" }, h("b", {}, s.id), h("span", { cls: "csx-dim" }, s.title || ""), h("span", { cls: "csx-spacer" }), add));
    for (const x of sfxList) {
      const xTakes = x.takes || [];
      const ids = { shot: s.id, sfx: x.id };
      row.append(h("div", { cls: "csx-row csx-fx" },
        ctx.field("Sound", ctx.inp(x, "prompt", { placeholder: "water dripping in a stone cave, soft echo" }), true),
        ctx.field("At (s)", ctx.inp(x, "at_s", { type: "number", step: 0.1 })), ctx.field("Length (s)", ctx.inp(x, "seconds", { type: "number", step: 0.5 })),
        h("label", { cls: "csx-row" }, ctx.inp(x, "bed", { type: "bool" }), "bed"),
        ctx.field("Engine", sel(h, x, "engine", [{ value: "", label: "Default (MOSS)" }, ...SFX_ENGINES], () => ctx.dirty())),
        h("button", { onclick: async () => {
          const eng = x.engine || p.audio.engines?.sfx || "moss_sfx";
          let extra = { confirm: "GENERATE" };
          if (eng === "elevenlabs_sfx") { extra = await spend(ctx, "sfx", "", x.seconds); if (!extra) return; }
          else { if (!(await busyGuard(ctx))) return; if (!(await ctx.confirmBox("Make sound", `${s.id} ${x.id} (${eng}, ${x.seconds} s): ${x.prompt}`, "Make sound"))) return; }
          const j = await ctx.serverAction("/cs/api/audio/sfx", { ...ids, ...extra });
          if (j.ok) ctx.toast(`Sound ${j.take.id} ready`, "pass");
        } }, "Make sound"),
        h("button", { cls: "csx-ghost", onclick: () => { s.sfx = s.sfx.filter((y) => y !== x); ctx.dirty(); ctx.render(); } }, "Remove")));
      if (xTakes.length) row.append(h("div", { cls: "csx-takes" }, xTakes.slice().reverse().map((t) => takeRow(ctx, "sfx", x, ids, t))));
    }
    fx.append(row);
  }
  // lip-sync
  const ls = shots.filter((s) => s.audio_mode === "infinitetalk");
  const lip = h("div", { cls: "csx-panel" }, h("h3", {}, "Lip-sync"),
    h("div", { cls: "csx-dim" }, ls.length ? "InfiniteTalk renders these shots from the start frame and the chosen dialogue takes (480p, 25 fps). Each run is its own click." : "No shots use lip-sync. Set a shot's sound to 'Lip-sync the dialogue take' in its drawer."),
    ls.map((s) => h("div", { cls: "csx-row" }, h("b", {}, s.id), h("span", { cls: "csx-dim" }, s.title || ""), h("span", { cls: "csx-spacer" }),
      h("button", { onclick: async () => { const j = await ctx.serverAction("/cs/api/lipsync/graph", { shot: s.id, validate: true }); if (j.ok) ctx.toast(j.validation?.valid ? `Graph is valid: ${j.info.chunks} part${j.info.chunks === 1 ? "" : "s"}, ${j.info.audio_s} s` : "Graph problem: " + JSON.stringify(j.validation?.node_errors || j.validation?.error).slice(0, 300), j.validation?.valid ? "pass" : "warn", 8000); } }, "Check graph"),
      h("button", { cls: "csx-primary", onclick: async () => { if (!(await ctx.confirmBox("Queue lip-sync", `${s.id}: InfiniteTalk from the start frame and the shot's dialogue.\nOne video run on the local GPU (several minutes). No retries.`, "Queue lip-sync"))) return; const j = await ctx.serverAction("/cs/api/lipsync/queue", { shot: s.id, confirm: "QUEUE" }); if (j.ok) ctx.toast(`Queued as take ${j.take}. Refresh in Animate when it has finished.`, "pass"); } }, iconEl("play"), "Queue lip-sync"))));
  // mix
  const m = p.audio.mix;
  const lm = p.audio.last_mix;
  const mix = h("div", { cls: "csx-panel" }, h("h3", {}, "Mix and stems"),
    h("div", { cls: "csx-row" }, ctx.field("Dialogue (dB)", ctx.inp(m, "dialogue_db", { type: "number", step: 0.5 })), ctx.field("Music (dB)", ctx.inp(m, "music_db", { type: "number", step: 0.5 })),
      ctx.field("Effects (dB)", ctx.inp(m, "sfx_db", { type: "number", step: 0.5 })), ctx.field("Loudness target (LUFS)", ctx.inp(m, "target_lufs", { type: "number", step: 0.5 })),
      h("label", { cls: "csx-row" }, ctx.inp(m, "duck", { type: "bool" }), "Music dips under speech")),
    h("div", { cls: "csx-row" },
      h("button", { cls: "csx-primary", onclick: async () => { if (!(await ctx.confirmBox("Make mix", "ffmpeg on the CPU: the mix plus dialogue, music and effects stems, and an animatic with the mix.", "Make mix"))) return; const j = await ctx.serverAction("/cs/api/audio/mix", { confirm: "RENDER", animatic: true }); if (j.ok) ctx.toast(`Mix ready: ${j.lufs} LUFS`, "pass"); } }, iconEl("audio-lines"), "Make mix"),
      h("button", { disabled: !lm, onclick: async () => { const j = await ctx.serverAction("/cs/api/audio/export_stems", {}); if (j.ok) ctx.toast("Resolve timeline written with A1 dialogue, A2 music, A3 effects", "pass", 7000); } }, "Export for Resolve with stems")),
    lm ? h("div", {}, h("div", { cls: "csx-dim" }, `Last mix ${String(lm.made || "").replace("T", " ")} · ${lm.lufs ?? "?"} LUFS · peak ${lm.true_peak ?? "?"} dBTP`),
      ["mix", "dialogue", "music", "effects"].map((k) => lm.files?.[k] ? h("div", { cls: "csx-row" }, h("span", { cls: "csx-stem" }, k), player(ctx, lm.files[k])) : null)) : h("div", { cls: "csx-dim" }, "No mix yet."));
  // ElevenLabs
  const el = p.audio.elevenlabs;
  const eleven = h("details", { cls: "csx-panel" }, h("summary", {}, `ElevenLabs (cloud, uses credits) · ${el.enabled ? "on" : "off"}`),
    h("div", { cls: "csx-dim" }, "Off by default. When on, every run shows a credit estimate and waits for your Spend click. The key stays in ComfyUI's environment and is never shown."),
    h("label", { cls: "csx-row" }, ctx.inp(el, "enabled", { type: "bool", after: () => ctx.render() }), "Allow ElevenLabs runs"),
    h("div", { cls: "csx-row" }, ctx.field("Model", ctx.inp(el, "model")), ctx.field("Credits per character", ctx.inp(el, "credits_per_char", { type: "number", step: 0.1 })),
      ctx.field("SFX credits per second", ctx.inp(el, "sfx_credits_per_s", { type: "number", step: 1 }))));
  body.append(cues, fx, lip, mix, engBox, eleven);
}

// ---------------------------------------------------------------- shot drawer section
export function drawerAudio(ctx, s, changed) {
  const { h, S } = ctx;
  const p = S.p;
  const f = L.fitState(p, s);
  const mode = s.audio_mode || "ambience";
  const lines = (s.dialogue || []).filter((d) => d && String(d.line || "").trim());
  return h("div", {},
    h("div", { cls: "csx-section-title" }, "Sound"),
    ctx.field("How this shot gets its voice", sel(h, s, "audio_mode", L.AUDIO_MODES, () => changed()), true),
    h("div", { cls: "csx-row" }, fitPill(h, f), h("span", { cls: "csx-dim" }, lines.length ? `${lines.length} line${lines.length === 1 ? "" : "s"}` : "No dialogue")),
    mode === "h3_voice" ? h("div", { cls: "csx-hint" }, "H3 hears each speaker's locked voice as a reference and speaks the line. Uses the Ref2VA model.") : null,
    mode === "infinitetalk" ? h("div", { cls: "csx-hint" }, "Make the dialogue take first, then queue lip-sync from Sound.") : null,
    h("div", { cls: "csx-row" }, h("button", { onclick: () => ctx.goto("dialogue", s.id) }, iconEl("arrow-right"), "Open in Dialogue")));
}
