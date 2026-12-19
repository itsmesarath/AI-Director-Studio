// Pure helpers for the shot "Look" controls (no DOM). Same rules as cs_prompting.py; the data comes
// from /cs/api/vocab -> prompting (web/cs/prompting_data.json), so both sides use the same words.
export const LOOK_DEFAULTS = { aperture: "auto", atmosphere: "none", backlight: false, light_preset: "" };

const byValue = (list, v) => (list || []).find((o) => o.value === v);

export function resolveAperture(D, shot) {
  const a = (shot && shot.aperture) || "off"; // missing = shot from before v6: unchanged prompt
  if (a === "off") return [null, "off"];
  if (a !== "auto" && byValue(D.apertures, a)) return [a, "manual"];
  const size = (shot && shot.size) || "";
  if (!size) return [null, "auto"];
  if (shot.function === "establish" && (size === "WS" || size === "EWS")) return [D.auto_establishing, "auto"];
  return [D.auto_aperture[size] || null, "auto"];
}

export function dofPhrase(D, shot) {
  const [f] = resolveAperture(D, shot);
  return f ? byValue(D.apertures, f)?.phrase || "" : "";
}

export function atmospherePhrase(D, shot, hasPeople = false) {
  const key = (shot && shot.atmosphere) || "none";
  const back = !!(shot && shot.backlight);
  const a = byValue(D.atmospheres, key);
  if (key === "none" || !a || !a.phrase) return back ? D.backlight_alone || "backlit, a soft rim of light outlining the subject" : "";
  let p = back ? a.backlit : a.phrase;
  if (hasPeople && ["smoke", "incense", "mist", "thin_haze"].includes(key)) p += ", " + (D.faces_clear || "kept thin so faces stay clear");
  return p;
}

export function lightPhrase(D, shot) {
  return byValue(D.lights, (shot && shot.light_preset) || "")?.phrase || "";
}

// What the look settings add to the prompt, in the order the server uses.
export function lookPreview(D, shot) {
  const hasPeople = !!(shot && (shot.cast || []).length);
  return [dofPhrase(D, shot), lightPhrase(D, shot), atmospherePhrase(D, shot, hasPeople)].filter(Boolean).join(", ");
}

// Short label for cards: "f/2.8 auto · thin haze, backlit · golden hour"
export function lookSummary(D, shot) {
  const bits = [];
  const [f, src] = resolveAperture(D, shot);
  if (f) bits.push(f + (src === "auto" ? " auto" : ""));
  const a = (shot && shot.atmosphere) || "none";
  if (a !== "none") bits.push((byValue(D.atmospheres, a)?.label || a).toLowerCase() + (shot.backlight ? ", backlit" : ""));
  else if (shot && shot.backlight) bits.push("backlit");
  const lp = shot && shot.light_preset;
  if (lp && byValue(D.lights, lp)) bits.push(byValue(D.lights, lp).label.toLowerCase());
  return bits.join(" · ");
}

export function autoApertureLabel(D, shot) {
  const [f] = resolveAperture(D, { ...shot, aperture: "auto" });
  return f ? `Auto: ${f} for this shot size` : "Auto: pick a shot size first";
}
