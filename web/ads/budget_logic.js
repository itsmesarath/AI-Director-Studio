// AI Director Studio: what is left to make and the time it adds up to, in words. Pure: no page, no request.
// The numbers come from the server (ads/budget.py), which reads the finished runs of every film on this computer.
// Where no run like it has finished the time is "not known yet": it is never guessed here either.

// Minutes as the run list says them: "about 40 s", "about 4 min", "about 3 h 5 min". Nothing for a time that is not known.
export function minutesWord(m) {
  if (m == null || !Number.isFinite(Number(m))) return "";
  const x = Number(m);
  if (x < 1) return `about ${Math.max(1, Math.round(x * 60))} s`;
  const min = Math.round(x);
  if (min < 90) return `about ${min} min`;
  return `about ${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ""}`;
}

const filmWord = (s) => { const x = Math.round(Number(s) || 0); return x >= 60 ? `${Math.floor(x / 60)} min ${String(x % 60).padStart(2, "0")} s` : `${x} s`; };
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// The lines at the top of the run list -> [{ text, warn }]. Nothing when nothing is left and nothing waits.
export function budgetLines(b) {
  if (!b) return [];
  const out = [];
  const pictures = (g, one, many) => {
    if (!g || !g.left) return;
    const known = g.left - (g.unknown || 0), t = minutesWord(g.minutes);
    out.push({ text: `${count(g.left, one, many)} to make: ${!known ? "the time is not known yet" : g.unknown ? `${t} for ${known} of them, the others not known yet` : t}.` });
  };
  pictures(b.library, "Library picture", "Library pictures");
  pictures(b.stills, "still", "stills");
  const c = b.clips || {}, qs = c.qualities || [];
  if (c.left) {
    out.push({ text: `${count(c.left, "clip", "clips")} to make, ${filmWord(c.seconds)} of film, one take each: `
      + (qs.length ? qs.map((q) => `${minutesWord(q.minutes)} at ${q.label}`).join(", ") : "the time is not known yet") + "." });
    for (const q of qs) {
      if (q.over) out.push({ warn: true, text: `${q.over === 1 ? "1 of these clips is" : `${q.over} of these clips are`} longer than any clip that has finished at ${q.label} on this computer (${q.longest} frames).` });
    }
  }
  const waits = [b.stills && b.stills.choose ? count(b.stills.choose, "still", "stills") : "", c.review ? count(c.review, "clip", "clips") : ""].filter(Boolean);
  if (waits.length) out.push({ text: `Made and waiting for your choice: ${waits.join(" and ")}. Choosing costs no engine time.` });
  return out;
}

// The time on one row of "Ready to make" -> { text, title }, or null when no run like it has finished here.
export function rowTime(b, e) {
  const m = b && b.rows ? b.rows[`${e.kind}:${e.id}`] : null;
  if (m == null) return null;
  const q = e.kind === "clip" ? ((b.clips && b.clips.qualities) || []).find((x) => x.id === b.clips.shown) : null;
  return { text: minutesWord(m), title: q ? `One take at ${q.label}, going by the clips that have finished on this computer` : "Going by the pictures of this size that have finished on this computer" };
}

export const qualityName = q => ({ltx25:"LTX-2.5 · Preview",ltx25_hd:"LTX-2.5 · Final",pih3_1080:"pi-H3 · 1080p"}[q]||q);
