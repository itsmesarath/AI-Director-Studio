// The seed on a run card, with no page in them (tested with node --test).
// The rule: a press with the box empty sends no seed, and the Studio's server then picks a new one for that take.
// A seed typed in the box is sent as it is: that is how a take is made again on purpose.

const MAX = 9007199254740991;  // the largest whole number the page can send exactly

// What goes to the server: nothing when the box is empty (or holds no whole number from 0 up), else the number.
export function seedToSend(text) {
  const t = String(text == null ? "" : text).trim();
  if (!/^\d+$/.test(t)) return undefined;
  const n = Number(t);
  return n <= MAX ? n : undefined;
}

// The seeds things were made with: [{n, seed}] from a shot's takes, a still's versions or an item's versions.
export function seedsMade(list) {
  return (list || []).map((x) => ({ n: x.n, seed: x.seed != null ? x.seed : x.provenance ? x.provenance.seed : null }))
    .filter((x) => x.seed != null).sort((a, b) => a.n - b.n);
}

// The line under the seed box. `what` is the thing made ("take", "still", "picture"); `made` comes from seedsMade.
export function seedWord(text, made, what = "take") {
  const t = String(text == null ? "" : text).trim();
  if (!t) return `Left empty, the Studio picks a new seed, so this ${what} is not the one before. To make a ${what} again, type its seed.`;
  const n = seedToSend(t);
  if (n === undefined) return `A seed is a whole number from 0 to ${MAX}. This is not one, so the Studio picks a new seed.`;
  const same = (made || []).filter((x) => Number(x.seed) === n).map((x) => x.n);
  if (!same.length) return `Seed ${n}. No ${what} of this was made with it yet.`;
  const which = same.length === 1 ? `${what[0].toUpperCase() + what.slice(1)} ${same[0]} was` : `${what[0].toUpperCase() + what.slice(1)}s ${same.slice(0, -1).join(", ")} and ${same[same.length - 1]} were`;
  return `${which} made with seed ${n}. With the same wording and the same settings, this run gives the same ${what} again.`;
}
