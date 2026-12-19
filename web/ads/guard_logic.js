// Ask before a change drops the words in force (Phase 2, step 2), the pure parts. No DOM: tested with node --test.
// The server refuses a change that would stop words the owner chose (a fresh accepted prompt, wording typed on the last
// run) from being used, in any shot, with 409 and `drops`: [{shot, kind, from, label, removed}]. Nothing is written until
// the page sends the same request again with use: "fields". There is no "keep my prompt": it would keep old speaker ids
// and respect lines.

const lowerFirst = (s) => (s ? s[0].toLowerCase() + s.slice(1) : "");

// One line of a band: which shot, the clip or the still, and where the words came from. A drop with no shot (sent by an
// older server) reads as Phase 1 wrote it.
export function dropLine(d) {
  const kind = d && d.kind === "still" ? "still" : "clip";
  const acc = d && d.from === "prompter";  // "hand": written by hand in Edit the shot (step 5b), named as your wording
  if (!d || !d.shot) return `The ${kind}: ${acc ? `the prompt accepted in the Prompter (${d && d.label})` : (d && d.label) || "your wording"}.`;
  const src = acc ? `the prompt accepted in the Prompter (${d.label})` : lowerFirst(d.label || "Your wording");
  return `${d.shot}'s ${kind}: ${src}${d.removed ? ", which goes with the shot" : ""}.`;
}

// What happens to each kind, said once under the lines.
export function afterLine(drops) {
  const kept = drops.filter((d) => !d.removed);
  const acc = kept.some((d) => d.from === "prompter"), hand = kept.some((d) => d.from === "hand"), typed = kept.some((d) => d.from === "typed"), gone = drops.some((d) => d.removed);
  return [acc ? "An accepted prompt is kept, not deleted: it stays with the shot, marked out of date." : "",
    hand ? "Wording written by hand is kept, not deleted: Write the prompt by hand, in Edit the shot, still shows it, marked out of date." : "",
    typed ? "Typed wording stays with its run, in the run log. The run card only shows the words now." : "",
    gone ? "A shot that is taken out or planned again takes its words with it." : "",
    kept.length ? "H3 would read the words built from the fields." : ""].filter(Boolean).join(" ");
}

export const CHANGE_IT = "Change it, and use the words from the fields";
export const LEAVE_IT = "Don't change it";
export const NOT_CHANGED = "Nothing was changed. The words in use stay as they are.";

// The band every guarded change shows (askDrops in ui.js). -> null when there is nothing to ask.
export function changeBand(drops) {
  if (!Array.isArray(drops) || !drops.length) return null;
  return { title: "Before this change", lead: "This change means these words would stop being used:", lines: drops.map(dropLine), after: afterLine(drops), buttons: [CHANGE_IT, LEAVE_IT] };
}

// Should the page ask about this refusal? The drops, or null. Save the shot (shot/edit) asks in its own band, inside its
// dialog. Change it sends the request again with use: "fields" and `seen`, the drops the band showed: the server asks
// again only when more words would stop being used by then (another tab, Direct every shot), and then the band is shown
// again with all of them. A request sent with `use` and nothing seen is never asked about again.
export function dropsToAsk(path, err, body) {
  if (!err || err.status !== 409 || !err.more || !Array.isArray(err.more.drops) || !err.more.drops.length) return null;
  if (String(path).endsWith("/ads/api/shot/edit") || (body && body.use && !Array.isArray(body.seen))) return null;
  return err.more.drops;
}

// The kind of note a refusal is shown with: Don't change it is the owner's own choice, not a fault, so its note is a
// plain one (it goes by itself) whatever the screen asked for.
export const noteKind = (text, kind) => (String(text) === NOT_CHANGED ? "info" : kind);
