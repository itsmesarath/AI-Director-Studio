// AI Director Studio: Settings. Which AI the Studio writes with: the local one on this computer (free), or a model of
// Claude, OpenAI or Gemini, paid from your own account with them. A key is typed here once, checked, kept in the
// environment of your Windows account and never shown again. Nothing on this page writes a word or spends money.
import { h, icon, btn, field, keepPlace } from "./ui.js";
import { money, perMillion } from "./settings_logic.js";
import {modelCenter} from "./model_center.js";

export { money, perMillion };

export async function openSettings(ctx) {
  const { get, post, toast, dialog } = ctx;
  const st = { v: null, busy: "", err: {}, ask: "", load: "" };
  const body = h("div", { cls: "ads-settings" }, h("p", { cls: "t-body dim" }, "Reading the settings."));
  const d = dialog("Settings", body, [btn("Close", { onclick: () => d.remove() })]);
  d.querySelector(".ads-dialog").classList.add("is-wide");

  const run = async (what, pid, fn) => {
    st.busy = what + pid; st.err[pid] = ""; draw();
    try {
      st.v = (await fn()).settings;
      if (ctx.S?.data) {
        ctx.S.data.local_model = st.v.local?.adaptive&&!st.v.local?.vision_route?"Adaptive Qwen":st.v.local?.model;
        ctx.S.data.cloud = st.v.active;
        if (ctx.S.page === "story" && (pid === "ai" || pid === "local" || what === "off")) ctx.renderWork?.();
      }
    } catch (e) { st.err[pid] = e.message; }
    st.busy = ""; draw();
  };

  const provider = (p) => {
    const busy = (w) => st.busy === w + p.id;
    const head = h("div", { cls: "ads-prow" }, h("p", { cls: "t-body", style: { fontWeight: 600 } }, p.name), h("span", { cls: "t-meta" }, p.maker === p.name ? "" : p.maker),
      h("span", { cls: "ads-pill", "data-state": p.connected ? "approved" : "missing", style: { marginLeft: "auto" } }, p.connected ? "Connected" : "Not connected"));
    if (!p.connected) {
      const box = h("input", { type: "password", autocomplete: "off", spellcheck: "false", "aria-label": `${p.name} key`, placeholder: `Paste the key from ${p.keys_at}`,
        onkeydown: (e) => { if (e.key === "Enter") go.click(); } });
      const go = btn(busy("connect") ? "Checking the key" : "Connect", { main: true, disabled: !!st.busy, onclick: () => {
        const key = box.value; box.value = "";  // the key leaves the page as soon as it is sent
        run("connect", p.id, () => post("/ads/api/settings/connect", { provider: p.id, key }));
      } });
      return h("section", { cls: "ads-prov" }, head, h("div", { cls: "ads-keyrow" }, h("label", { cls: "ads-field" }, box), go),
        st.err[p.id] ? h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, st.err[p.id]) : null);
    }
    const names = p.models.slice(0, 3).map((m) => m.name).join(", ");
    return h("section", { cls: "ads-prov" }, head,
      h("p", { cls: "t-meta" }, p.why || `${p.models.length} models, newest first: ${names}${p.models.length > 3 ? " and more" : ""}. Key: ${p.source}.`),
      st.ask === p.id
        ? h("div", { cls: "ads-prow" }, h("span", { cls: "t-body grow" }, `Take the ${p.name} key off this computer?`),
          btn("Remove the key", { disabled: !!st.busy, onclick: () => { st.ask = ""; run("off", p.id, () => post("/ads/api/settings/disconnect", { provider: p.id })); } }),
          btn("Keep it", { quiet: true, onclick: () => { st.ask = ""; draw(); } }))
        : h("div", { cls: "ads-prow" },
          btn(busy("list") ? "Asking" : "Ask for the list again", { quiet: true, disabled: !!st.busy, title: `Ask ${p.name} which models this key reaches now`, onclick: () => run("list", p.id, () => post("/ads/api/settings/models", { provider: p.id })) }),
          btn("Disconnect", { quiet: true, disabled: !!st.busy, onclick: () => { st.ask = p.id; draw(); } })),
      st.err[p.id] ? h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, st.err[p.id]) : null);
  };

  const chooser = () => {
    const v = st.v, local = v.local || {}, on = v.providers.filter((p) => p.connected && p.models.length);
    const cur = v.ai.use === "cloud" && v.active ? `${v.ai.provider}|${v.ai.model}` : "local";
    const sel = h("select", { "aria-label": "The AI the Studio writes with", disabled: !!st.busy, onchange: (e) => {
      const [provider, model] = e.target.value.split("|");
      run("choose", "ai", () => post("/ads/api/settings/ai", model ? { use: "cloud", provider, model } : { use: "local" }));
    } },
      h("option", { value: "local", selected: cur === "local" }, `The local AI on this computer${local.model ? " (" + local.model + ")" : ""}: free`),
      on.map((p) => h("optgroup", { label: p.name }, p.models.map((m) => h("option", { value: `${p.id}|${m.id}`, selected: cur === `${p.id}|${m.id}` },
        `${m.name}${m.name === m.id ? "" : " (" + m.id + ")"}${m.price ? `: $${m.price.in} in, $${m.price.out} out` : ""}`)))));
    const a = v.active;
    let about;
    if (!a) {
      about = h("p", { cls: "t-meta" }, on.length ? "Writing with the local AI. Choose a model above to write with it instead."
        : "Writing with the local AI. Connect Claude, OpenAI or Gemini below, and their newest models appear in this list.");
    } else {
      const pin = h("input", { type: "number", min: "0", step: "0.01", "aria-label": "Price for a million tokens in, US dollars", placeholder: "in", value: a.price ? a.price.in : "" });
      const pout = h("input", { type: "number", min: "0", step: "0.01", "aria-label": "Price for a million tokens out, US dollars", placeholder: "out", value: a.price ? a.price.out : "" });
      // optional: what a million tokens read from the cache cost. Left empty, the Studio counts a tenth of the price in.
      const pread = h("input", { type: "number", min: "0", step: "0.01", "aria-label": "Price for a million tokens read from the cache, US dollars (optional)", placeholder: "cache", title: "Optional. Left empty, a tenth of the price in is counted.",
        value: a.price && a.price.read != null ? a.price.read : "" });
      about = [h("p", { cls: "t-meta" }, a.price ? `${a.name}: ${perMillion(a.price)} (${a.price.from}). Each use is paid from your ${a.maker} account; the Studio shows the cost beside the button, and what was used after.`
        : `The Studio does not know what ${a.name} costs. Type its price (US dollars for a million tokens: in, out and, when you know it, read from the cache) to see costs before you press a button.`),
      h("div", { cls: "ads-keyrow is-price" }, h("label", { cls: "ads-field" }, pin), h("label", { cls: "ads-field" }, pout), h("label", { cls: "ads-field" }, pread),
        btn("Save the price", { quiet: true, disabled: !!st.busy, onclick: () => run("price", "ai", () => post("/ads/api/settings/price", { provider: a.provider, model: a.model, in: pin.value, out: pout.value, read: pread.value })) }))];
    }
    return h("section", { cls: "ads-prov" }, field("Write with", h("span", { cls: "ads-select" }, sel, icon("down", 14))), about,
      st.err.ai ? h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, st.err.ai) : null);
  };

  function localPanel(v) {
    const ai = v.local;
    if (!ai?.models?.length) return null;
    const save = (model, fallback) => run("local", "local", () =>
      post("/ads/api/settings/local", {model:model==="adaptive"?ai.models[0]:model, fallback,adaptive:model==="adaptive"}));
    const select = h("select", {"aria-label":"Local model", disabled:!!st.busy,
      onchange:e=>save(e.target.value, ai.fallback)},
      ai.available.includes(ai.models[0])?h("option",{value:"adaptive",selected:!!ai.adaptive&&!ai.vision_route},"Adaptive Qwen"):null,
      ai.models.map(model=>{
        const installed = ai.available.includes(model);
        const title = model === "qwen4:35b-a3b" ? "Qwen4 35B A3B" : model==="inkling-2-mini:26b-a5b-iq4_NL"?"Inkling 2 Mini · IQ4_NL":model===ai.models[0]?"Qwen 3.5 9B":model;
        return h("option", {value:model, selected:(!ai.adaptive||!!ai.vision_route)&&ai.model===model, disabled:!installed},
          title + (installed ? "" : ai.reachable ? " · Not installed" : " · Offline"));
      }));
    return h("section",{cls:"ads-prov"},
      h("div",{cls:"ads-prow"},h("strong",{},"Local intelligence"),
        h("span",{cls:"ads-pill","data-state":ai.installed?"approved":"missing",style:{marginLeft:"auto"}},
          ai.installed?"Local AI ready":ai.reachable?"Model missing":"Local AI offline")),
      h("div",{cls:"ads-prow"},btn("Model Center",{main:!ai.installed,onclick:()=>
        modelCenter(ctx,ai,()=>run("refresh","local",()=>get("/ads/api/settings")))}),
        h("span",{cls:"t-meta"},"Install models or add a new Ollama release")),
      field("Local model", h("span",{cls:"ads-select"},select,icon("down",14))),
      ai.model==="inkling-2-mini:26b-a5b-iq4_NL"?h("p",{cls:"t-meta"},"Inkling 2 Mini is experimental. Check visual reports against the original still, especially left and right. Qwen 3.5 is recommended for reviews."):null,
      ai.vision_route?h("div",{cls:"ads-prov"},
        h("strong",{},"Adaptive Director"),
        h("p",{cls:"t-meta"},"Script and planning · SmolSwarm 9B × 4"),
        h("p",{cls:"t-meta"},"Image checks and repair review · "+ai.vision_route.model),
        h("p",{cls:"t-meta"},"SmolSwarm covers visual checks when Muse cannot fit. Each request releases GPU memory before rendering.")):
        ai.adaptive?h("p",{cls:"t-meta"},"Adaptive Qwen switches models according to task and available memory."):null,
      ai.planning_route?h("p",{cls:"t-meta"},"Planning now · "+ai.planning_route.model+" · "+ai.planning_route.reason):null,
      ai.memory&&ai.models.includes("qwen4:35b-a3b")?h("details",{},
        h("summary",{cls:"t-meta",style:{cursor:"pointer"}},"Qwen 4 · Check available memory"),
        h("p",{cls:"t-meta"},ai.memory.vram_free+" of "+ai.memory.vram+" GiB GPU memory free · "+
          ai.memory.ram_free+" of "+ai.memory.ram+" GiB system memory available when Settings opened."),
        h("p",{cls:"t-meta"},"Ollama’s Qwen 4 35B vision package is about 37 GB. A smaller GPU may need CPU offloading. Context and images use extra memory. Test with rendering idle before relying on it for a film.")):null,
      h("label",{cls:"ads-prow",style:{cursor:"pointer"}},
        h("input",{type:"checkbox",checked:ai.fallback,disabled:!!st.busy,
          onchange:e=>save(ai.adaptive&&!ai.vision_route?"adaptive":ai.model,e.target.checked)}),
        "Continue locally when cloud credits or quota run out"),
      h("p",{cls:"t-meta"},"After a credit refusal, the local model takes over the request and remaining shots in that batch. Choose local AI under Write with to avoid API calls from the start."),
      !ai.installed ? h("p",{cls:"t-meta",style:{color:"var(--warn)"}},ai.why || "Select an installed model before using local AI.") : null,
      st.err.local ? h("p",{cls:"t-meta",style:{color:"var(--warn)"}},st.err.local) : null);
  }

  function draw() {
    if (!st.v) { body.replaceChildren(h("p", { cls: "t-body", style: { color: st.load ? "var(--warn)" : "var(--ink-3)" } }, st.load || "Reading the settings.")); return; }
    const sp = st.v.spend;
    // drawn again when a request starts and when it ends: the control you are in keeps the focus. A key is never
    // carried from the old box to the new one (ui.js leaves password boxes alone).
    keepPlace(body, [""], () => body.replaceChildren(
      h("p", { cls: "t-meta" }, "The AI that writes for you"),
      h("p", { cls: "t-body dim" }, "Choose a model for planning, shot direction and prompt editing. Local requests stay on this computer and use no API credits."),
      chooser(),
      localPanel(st.v),
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "Connections"),
      ...st.v.providers.map(provider),
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, sp.calls ? `This month: ${sp.calls} paid ${sp.calls === 1 ? "request" : "requests"}, about ${money(sp.cost)}${sp.unknown ? `, and ${sp.unknown} with no known price` : ""}.`
        : "No paid request has been made this month."),
      h("p", { cls: "t-meta dimmer" }, "A key is checked with the provider, then kept in the environment of your Windows account (ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY). It is not written to the Studio's files or logs, and is never shown again.")));
  }

  try { st.v = (await get("/ads/api/settings")).settings; } catch (e) { st.load = e.message; toast(e.message, "bad"); }
  draw();
}
