// AI Director Studio: Sizes. How big each character and thing really is, drawn side by side to scale, so a lantern as
// tall as the child who carries it is seen before any picture is made. A size is a person's standing height, or a
// thing's longest side, in centimetres. The Studio writes what follows from the sizes into every still and composed
// picture ("about the size of Mili's head"). A size the Studio guessed is shown as a guess and is not used until you
// accept it. Nothing here starts a run.
import { h, icon, btn, keepPlace } from "./ui.js";
import { bars, cmWord, sizesLabel } from "./sizes_logic.js";

export { sizesLabel };

export function openSizes(ctx) {
  const { S, post, reload, dialog } = ctx;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const accept = btn("Use the guesses", { onclick: async () => {
    try { const r = await post("/ads/api/library/sizes_accept", { name: S.name }); await reload(); draw(); why.style.color = ""; why.textContent = r.set.length ? `${r.set.length} set. Check each one.` : "There was nothing to set."; }
    catch (e) { fail(e); }
  } });
  const d = dialog("Sizes", body, [why, accept, btn("Close", { main: true, onclick: () => d.remove() })]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  // Don't change it (a size that would stop words being used, Phase 2 step 2): the boxes go back to the sizes as saved
  const fail = (e) => { if (e.declined) draw(); why.textContent = e.message; why.style.color = e.declined ? "" : "var(--warn)"; };

  const saveFields = async (id, fields) => {
    try { await post("/ads/api/library/text", { name: S.name, id, fields }); await reload(); draw(); why.style.color = ""; why.textContent = "Saved. Wide shots made from now on use it."; }
    catch (e) { fail(e); }
  };
  const save = async (id, value) => {
    try { await post("/ads/api/library/text", { name: S.name, id, fields: { size_cm: value } }); await reload(); draw(); why.style.color = ""; why.textContent = "Saved. Pictures made from now on use it."; }
    catch (e) { fail(e); }
  };

  function draw() {
    const z = S.data.sizes || { rows: [], checks: [] }, rows = z.rows, guessed = rows.filter((r) => r.source === "guessed").length;
    accept.style.display = guessed ? "" : "none";
    accept.replaceChildren(h("span", { cls: "ellipsis" }, `Use the ${guessed === 1 ? "guess" : guessed + " guesses"}`));
    const kids = [h("p", { cls: "t-body dim" }, "A person's standing height, or a thing's longest side, in centimetres. Every reference picture fills its own frame, so these numbers are how a picture knows a firefly from a child. The Studio writes what follows from them into each still and composed picture.")];
    if (!rows.length) kids.push(h("p", { cls: "t-body" }, "The Library has no characters or things yet."));
    else {
      kids.push(h("div", { cls: "ads-lineup", role: "img", "aria-label": "Everything side by side, to scale: " + rows.filter((r) => r.cm).map((r) => `${r.name} ${cmWord(r.cm)}`).join(", ") },
        bars(rows, 150).map((b) => h("div", { cls: "one", "data-kind": b.kind, "data-guess": String(b.guess), title: `${b.name}: ${cmWord(b.cm)}${b.guess ? " (a guess)" : ""}` },
          h("span", { cls: "bar", style: { height: b.px + "px" } }), h("span", { cls: "t-meta ellipsis" }, b.name)))));
      kids.push(h("div", { cls: "ads-sizerows" }, rows.map((r) => {
        const box = h("input", { type: "number", min: "0.05", max: "5000", step: "0.1", value: r.source === "set" ? r.cm : "", placeholder: r.cm ? String(r.cm) : "cm", "aria-label": `Size of ${r.name} in centimetres`,
          onchange: () => save(r.id, box.value) });
        return h("div", { cls: "row" }, icon(r.kind === "person" ? "person" : "object", 16), h("span", { cls: "t-body ellipsis" }, r.name), h("label", { cls: "ads-field" }, box), h("span", { cls: "t-meta" }, "cm"),
          h("span", { cls: "t-meta" }, r.source === "guessed" ? `A guess: ${cmWord(r.cm)}, ${r.beside}. Not used until it is set.` : r.cm ? r.beside.charAt(0).toUpperCase() + r.beside.slice(1) + "." : "No size, and no guess: type one."));
      })));
    }
    if ((z.places || []).length) {
      kids.push(h("p", { cls: "t-meta" }, "Places: one thing in each to measure people against"),
        h("div", { cls: "ads-sizerows is-places" }, z.places.map((pl) => {
          const what = h("input", { value: pl.what || "", maxlength: 80, placeholder: "each stepping stone", "aria-label": `What people are measured against in ${pl.name}`, onchange: () => saveFields(pl.id, { measure_what: what.value }) });
          const cm = h("input", { type: "number", min: "0.05", max: "5000", step: "1", value: pl.cm || "", placeholder: "cm", "aria-label": `How wide it is in ${pl.name}, in centimetres`, onchange: () => saveFields(pl.id, { measure_cm: cm.value }) });
          return h("div", { cls: "row" }, icon("place", 16), h("span", { cls: "t-body ellipsis" }, pl.name), h("label", { cls: "ads-field" }, what), h("label", { cls: "ads-field" }, cm), h("span", { cls: "t-meta" }, "cm across"));
        })));
    }
    if (z.checks.length) kids.push(h("p", { cls: "t-meta" }, "To look at"), h("ul", { cls: "ads-list" }, z.checks.map((c) => h("li", {}, icon("alert", 16), h("span", {}, c.text)))));
    // every box is drawn again after a save: the one you have moved on to keeps the focus and what you have typed in it
    keepPlace(body, [""], () => body.replaceChildren(...kids));
  }
  draw();
}
