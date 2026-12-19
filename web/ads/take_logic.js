// AI Director Studio: a take beside its still, in review. Pure: no page, no request.
// The measured notes come from the server (ads/takecheck.py); here is only what the page decides by rule.

// Why a take was rejected: one optional word, chosen after the reject (X stays one key). The server keeps it on the take.
// Additive (plan section 25, step 8): the first four are the words older projects carry; the rest are the lines of the
// Look for list the four do not already say. The same ids and words as ads/shotruns.py REASONS, in the same order.
export const REASONS = [["face", "The face"], ["motion", "The motion"], ["cut", "The cut"], ["sound", "The sound"],
  ["shape", "Morphing"], ["hands", "Hands or lettering"], ["people", "Extra people"], ["physics", "The physics"], ["sides", "Swapped sides"],
  ["camera", "The camera move"], ["end", "The end frame"], ["feeling", "The feeling"], ["colour", "The colour"]];
export const reasonWord = (r) => { const hit = REASONS.find((x) => x[0] === r); return hit ? hit[1].toLowerCase() : ""; };

// The still a take is shown beside -> { n, file, made } or null. `made`: it is the still the take records it was made
// from; otherwise it is the shot's approved still. A take that carries on from the clip before has no still.
export function stillOf(sh, take) {
  if (!take || take.carry) return null;
  const vs = ((sh && sh.still && sh.still.versions) || []).filter((v) => v.file);
  const was = take.provenance && take.provenance.still;
  const made = was ? vs.find((v) => v.n === was.n) : null;
  const v = made || vs.find((v) => v.n === sh.still.approved);
  return v ? { n: v.n, file: v.file, made: !!made } : null;
}

// What a take's check is kept under on the page: the project, the shot, the take and its file's hash.
export const checkKey = (name, sid, take) => `${name}|${sid}|${take.n}|${take.sha256 || ""}`;

// The strip of frames under the player: how wide it is drawn (each frame `tall` pixels high) and the words under each frame.
// `width` and `tall` together are the strip's shape, which the page holds open before the picture has loaded.
export function stripLayout(strip, tall = 88) {
  if (!strip || !strip.file || !(strip.labels || []).length) return null;
  const ratio = strip.width && strip.height ? strip.width / strip.height : 9 / 16;
  const each = Math.max(24, Math.round(tall * ratio));
  return { width: each * strip.labels.length, tall, cells: strip.labels.map((label, i) => ({ label, frame: (strip.frames || [])[i] })) };
}

// Is a take's check asked for (again)? When nothing is kept for it, or the film was read again since it was kept
// (a shot was edited, a take decided). A request that is already on its way is the page's to know, not this rule's.
export const askAgain = (had, data) => !had || had.data !== data;
// Is an answer kept for the next look? Only what was measured: "could not be measured" (the file was busy, ffmpeg was
// not there) is shown and asked for again the next time the take is looked at.
export const keepsCheck = (check) => !!(check && check.measured);

// The icon a line of the check is drawn with.
export const LEVEL_ICON = { ok: "check", warn: "alert", info: "dot" };
// How many of the lines ask for a look.
export const warnings = (check) => ((check && check.lines) || []).filter((l) => l.level === "warn").length;

// Pin a frame (ads/pin.py): a frame of a kept take becomes a draft version of a person, a place or a thing.
// Only a kept take offers it. The frame is the one the player shows at `seconds` (24 a second), the server's rule too.
export const FPS = 24;
export const canPin = (sh, take) => !!(take && sh && take.status === "kept" && sh.kept === take.n && /\.(mp4|mov|mkv|webm)$/i.test(take.file || ""));
// A take's frame count: add_take keeps it in provenance.frames (the file's own count), a stand-in may give it on the take.
export const takeFrames = (t) => Number((t && (t.frames || (t.provenance && t.provenance.frames))) || 0);
export function pinFrame(seconds, frames) {
  const s = Number(seconds);
  if (!Number.isFinite(s) || s < 0) return 0;
  const f = Math.floor(s * FPS + 1e-6);
  return frames ? Math.min(frames - 1, f) : f;
}
// The words for the frame in the dialog, and the choices of whom to pin it to: the shot's own first, then the rest.
export const pinWhat = (sid, n, frame) => `${sid}, take ${n}, at ${(frame / FPS).toFixed(2)} s (frame ${frame})`;
export const pinChoices = (targets) => (targets || []).map((t) => [t.id, `${t.name}${t.in_shot ? " (in this shot)" : ""}`]);
