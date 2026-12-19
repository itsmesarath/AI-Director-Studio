// v4 sound helpers. Pure functions, no DOM (tested in tests/js/v4.test.mjs). Mirrors cs_audio.py.
// Same keys and defaults as cs_audio.VOICE_DEFAULT (a new card needs no extra history step).
export const VOICE_DEFAULT = { engine: "voxcpm", description: "", language: "hi", seed: 1, sample: "", sample_text: "", sample_sha: "",
  synthetic: false, locked: false, locked_on: "", pace: 1.0, eleven_voice_id: "", notes: "" };
export const newVoice = () => ({ ...VOICE_DEFAULT });
export const WPS = { en: 2.5, hi: 2.75, sa: 1.75 };
export const LEAD_S = 0.3, TAIL_S = 0.5, GAP_S = 0.25;
export const LANGS = [{ value: "hi", label: "Hindi" }, { value: "sa", label: "Sanskrit" }, { value: "en", label: "English" }];
export const AUDIO_MODES = [
  { value: "ambience", label: "Video sound only (dialogue added in the mix)" },
  { value: "h3_voice", label: "H3 speaks the line in the locked voice" },
  { value: "infinitetalk", label: "Lip-sync the dialogue take (InfiniteTalk)" },
];
const DEV = /[\u0900-\u097F]/;
const BANNED = /\b(sounds? like|voice of|imitat\w*|impersonat\w*|clone|celebrity|actor|actress|singer)\b/i;

export const guessLang = (t) => (DEV.test(t || "") ? "hi" : "en");
export function words(t) {
  return String(t || "").replace(/\[[^\]]*\]|\([^)]*\)/g, " ").split(/\s+/).filter((w) => /[\p{L}\p{N}\u0900-\u097F]/u.test(w));
}
export function estimateLine(text, lang, pace = 1) {
  const l = (lang || guessLang(text)).slice(0, 2);
  const n = words(text).length;
  if (!n) return 0;
  return Math.round((n / ((WPS[l] || 2.5) * Math.max(0.5, Math.min(2, Number(pace) || 1)))) * 100) / 100;
}
export function cardOf(p, speaker) {
  const k = String(speaker || "").trim().toLowerCase();
  return ((p && p.cast) || []).find((c) => k && (String(c.id || "").toLowerCase() === k || String(c.name || "").toLowerCase() === k)) || null;
}
export function chosen(o) { return ((o && o.takes) || []).find((t) => t.id === o.take) || null; }
export function lineSeconds(p, d) {
  const t = chosen(d);
  if (t && Number(t.seconds) > 0) return { s: Math.round(Number(t.seconds) * 100) / 100, src: "take" };
  const v = (cardOf(p, d.speaker) || {}).voice || {};
  return { s: estimateLine(d.line, d.lang || v.language, v.pace), src: "estimate" };
}
export function shotNeed(p, s) {
  const ls = (s.dialogue || []).filter((d) => d && String(d.line || "").trim());
  if (!ls.length) return 0;
  let cur = LEAD_S;
  for (const d of ls) cur += lineSeconds(p, d).s + GAP_S;
  return Math.round((cur - GAP_S + TAIL_S) * 100) / 100;
}
export function fitState(p, s) {
  const need = shotNeed(p, s), planned = Number(s.length_s) || Number(s.target_s) || 0;
  if (!need) return { kind: "none", need, planned };
  if (planned && need > planned + 0.05) return { kind: need > 15 ? "split" : "long", need, planned };
  if (planned && planned - need > 4) return { kind: "slack", need, planned };
  return { kind: "fits", need, planned };
}
export function voiceProblems(card) {
  const v = (card && card.voice) || {};
  const out = [];
  if (!v.synthetic) out.push("Tick 'Designed voice, not a real person'.");
  const d = String(v.description || "").trim();
  if (v.engine !== "elevenlabs") {
    if (d.length < 12) out.push("Describe the voice: age, pitch, texture, pace, mood.");
    if (BANNED.test(d)) out.push("Describe the voice itself, not a real person, actor or singer.");
  }
  return out;
}
export function lockProblems(card) {
  const v = (card && card.voice) || {};
  const out = voiceProblems(card);
  if (v.engine === "elevenlabs" ? !v.eleven_voice_id : !v.sample) out.push(v.engine === "elevenlabs" ? "Pick one of your ElevenLabs designed voices." : "Make a voice sample first.");
  return out;
}
export function elevenEstimate(p, kind, text = "", seconds = 0) {
  const el = (p && p.audio && p.audio.elevenlabs) || { credits_per_char: 1, sfx_credits_per_s: 40 };
  if (kind === "tts") return Math.ceil(String(text || "").trim().length * (Number(el.credits_per_char) || 1));
  return Math.ceil(Math.max(0.5, Number(seconds) || 1) * (Number(el.sfx_credits_per_s) || 40));
}
export const BADGE = { ok: { cls: "csx-pass", text: "Free for commercial use" }, check: { cls: "csx-warn", text: "Read the licence condition" }, paid: { cls: "csx-warn", text: "Uses credits" } };
export function badgeOf(engine) { return BADGE[(engine && engine.badge) || "check"] || BADGE.check; }
export function linesTodo(p) {
  return ((p && p.shots) || []).flatMap((s) => (s.dialogue || []).filter((d) => d && String(d.line || "").trim() && !d.take).map((d) => ({ shot: s.id, d })));
}
export function nextSfxId(s) {
  const ids = new Set((s.sfx || []).map((x) => x.id));
  let n = (s.sfx || []).length + 1;
  while (ids.has("fx" + n)) n++;
  return "fx" + n;
}
export function nextCueId(p) {
  const cues = (p.audio && p.audio.music_cues) || [];
  const ids = new Set(cues.map((x) => x.id));
  let n = cues.length + 1;
  while (ids.has("m" + n)) n++;
  return "m" + n;
}
export function cueSpan(p, cue) {
  const shots = (p.shots || []).slice().sort((a, b) => (Number(a.scene) || 0) - (Number(b.scene) || 0) || (Number(a.order) || 0) - (Number(b.order) || 0));
  const ids = shots.map((s) => s.id);
  const a = ids.indexOf(cue.from_shot);
  if (a < 0) return null;
  let b = ids.indexOf(cue.to_shot); if (b < a) b = a;
  const len = shots.slice(a, b + 1).reduce((t, s) => t + (Number(s.length_s) || 1), 0);
  return { shots: ids.slice(a, b + 1), seconds: Math.round(len * 100) / 100 };
}
