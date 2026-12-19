import { castEvidence } from "./cast.js";
import { planRetake } from "./retakes.js";
import { h, btn } from "./ui.js";

const meta = text => h("p", { cls: "t-meta" }, text);

// An intentional change of scene is not a colour continuity warning.
// Only adjacent, kept shots are compared, never across holes in the timeline.
export function joinNote(before, current, limits) {
  const a = before?.edges?.last, b = current?.edges?.first;
  if (!a || !b) return null;
  const light = b[0] - a[0], colour = Math.hypot(b[1] - a[1], b[2] - a[2]);
  const warn = Math.abs(light) >= limits.light || colour >= limits.colour;
  return { warn, text: before.shot + " → " + current.shot + " · " +
    "Lightness " + (light > 0 ? "+" : "") + light.toFixed(1) + " L* · Colour distance " + colour.toFixed(1) + " in a*b*" };
}

// Only compare recorded inputs for a person present on both sides of this cut.
// Missing provenance and a different camera setup are not proof of a mismatch.
export function castChanges(a, b, library, names = {}) {
  if (!a?.kept || !b.kept || a.scene !== b.scene) return [];
  const notes = [];
  for (const id of new Set(b.uses.map(u => u.item))) {
    const person = library[id];
    if (person?.kind !== "person" || !a.uses.some(u => u.item === id)) continue;
    const left = castEvidence(a,id,person,library), right = castEvidence(b,id,person,library);
    const changed = (v,w) => v && w && v !== w;
    const who = (names[id] || id) + " · ";
    if (changed(left.source,right.source) || changed(left.sheetHash,right.sheetHash))
      notes.push(who + "Different reference files across this cut. Compare the two looks in Cast before choosing a common reference.");
    for (const [field,label] of [["sides","Screen side"],["looks","Eyeline"],["facing","Facing"]]) {
      const was = a[field]?.[id], now = b[field]?.[id];
      if (changed(was,now)) notes.push(who + label + " in the plan changes from " + was + " to " + now + ". Check the action across the cut.");
    }
  }
  return notes;
}

const fixes = {
  opening: "Compare the opening frame with its source. Check the selected still or previous frame before another preview.",
  cut: "Check the cut timing against the action. Trim an unwanted jump at the edge or split a complex action into shorter shots.",
  sharp: "Try trimming the soft ending. If it removes essential action, preview a shorter take.",
  drift: "Compare the opening and closing light. If the change is unwanted, try colour matching in Cut.",
  burn: "Check the last frames for excess grain. Trim the affected tail before extending this shot.",
  hold: "Trim an unplanned pause or start a new preview with a specific movement.",
  scene: "Compare the scene’s first kept clip and match its lighting in Cut if needed.",
  sound: "Check dialogue and the audio track before deciding whether the picture needs a retake."
};

export function suggestions(check, join) {
  const tips = new Set();
  if (!check.measured || !check.edges) tips.add("Check that the video opens and FFmpeg can read it, then repeat the check.");
  if (join?.warn) tips.add("Inspect the join before colour matching. Try matching exposure and colour in Cut if the lighting should stay constant.");
  for (const l of check.lines) if (l.level === "warn" && Object.hasOwn(fixes,l.category)) tips.add(fixes[l.category]);
  return [...tips];
}

export function filmCheck(ctx, shots, continuity) {
  const { S } = ctx, p = S.data.project, name = S.name;
  const kept = shots.filter(s => s.kept != null);
  const area = h("section", { cls: "dir-stack dir-check" });
  if (S.filmCheck?.rev !== p.rev) S.filmCheck = null;
  function paint() {
    const scan = S.filmCheck;
    const run = btn(scan?.running ? (scan.stop ? "Stopping…" : "Stop after clip") : scan ? "Check again" : "Check kept clips", {
      main: true, disabled: !kept.length || !!(scan?.running && scan.stop),
      onclick: () => { if (scan?.running) { scan.stop = true; paint(); } else start(); }
    });
    const results = scan?.results || [];
    const flags = results.filter(r => r.flags).length;
    const status = !scan ? kept.length + " of " + shots.length + " shots have kept clips" :
      (scan.running ? "Checking " + scan.current : scan.message || "Finished") +
      " · " + results.length + " / " + kept.length + " checked · " + flags + " to review";
    const header = h("div", { cls: "dir-row" }, h("h2", { cls: "t-section" }, "Film check"), run,
      h("span", { cls: "t-meta", role: "status" }, status));
    const details = meta("Local checks for cuts, softness, colour and sound. Join readings compare trimmed frames before colour matching. A change can be intentional.");
    const cards = results.filter(r => !scan.only || r.flags).map(r => {
      const c = r.check;
      return h("article", { cls: "dir-result", "data-checked-shot":r.shot.id, "data-flag": String(!!r.flags) },
        h("div", { cls: "dir-row" }, h("strong", {}, r.shot.id + " · Take " + r.shot.kept),
          meta(!c.measured ? "Unmeasured" : r.flags ? "Review" : "No warnings"),
          btn("Open shot", { quiet: true, onclick: () => ctx.goTo({ kind: "clip", id: r.shot.id }) }),
          btn("Review takes", { quiet: true, onclick: () => ctx.review(r.shot.id) }),
          btn("Visual review", { quiet:true, title:"Preview the AI request for this kept shot", onclick: () => {
            S.creative = { visual:true, group:"shot-" + r.shot.id, note:"", script:false };
            S.directorTab = "Creative Director";
            ctx.renderWork();
            S.root.querySelector(".ads-work").scrollTop = 0;
          } }),
          r.flags ? btn("Plan retake", { onclick: () => planRetake(ctx,r.shot,"Film check",
            [...r.changes,r.join?.warn && r.join.text,...c.lines.filter(l=>l.level==="warn").map(l=>l.text),...r.tips].filter(Boolean).join("\n").slice(0,1600)) }) : null,
          r.flags ? btn("Prepare retake", { title: "Open the Preview card. No clip starts here.", onclick: () => ctx.prepareRetake(r.shot.id) }) : null,
          r.previous ? btn("Check join", { quiet: true, onclick: () => continuity(ctx, r.previous, r.shot) }) : null),
        r.changes.map(text => h("p", { cls:"dir-warn" }, text)),
        r.join ? h("p", { cls: r.join.warn ? "dir-warn" : "t-meta" }, r.join.text) : null,
        !c.edges ? meta("The boundary frames could not be measured.") : null,
        c.lines.filter(l => l.level === "warn" || !c.measured).map(l => h("p", { cls: "dir-warn" }, l.text)),
        r.tips.length ? h("div", {}, h("strong", {}, "Suggested next steps"), h("ul", {}, r.tips.map(t => h("li", {}, t)))) : null,
        c.measured ? h("details", { open: !!r.open, ontoggle: e => { r.open = e.target.open; } },
          h("summary", {}, "Frame strip and measurements"),
          c.strip ? h("img", { loading: "lazy", src: "/ads/api/shot/take_strip?" + new URLSearchParams({ name, file: c.strip.file }), alt: c.strip.labels.join(", ") }) : null,
          c.lines.filter(l => l.level !== "warn").map(l => meta(l.text))) : null);
    });
    area.replaceChildren(header, details);
    if (results.length) area.append(btn(scan.only ? "Show all results" : "Only warnings and unreadable clips", {
      quiet: true, onclick: () => { scan.only = !scan.only; paint(); }
    }));
    if (scan?.only && !cards.length) area.append(meta("No flagged clips so far."));
    area.append(...cards);
    if (scan?.stale) area.append(btn("Refresh project", { onclick: ctx.reload }));
  }
  async function start() {
    const scan = S.filmCheck = { rev: p.rev, running: true, results: [], current: "" };
    const byId = new Map();
    for (const [i, shot] of shots.entries()) {
      if (!shot.kept) continue;
      if (scan !== S.filmCheck || S.name !== name || p.rev !== S.data?.project.rev || !S.root?.isConnected) return;
      if (scan.stop) { scan.message = "Stopped"; break; }
      scan.current = shot.id; scan.paint = scan.paint || paint; scan.paint();
      try {
        const { check, limits } = await ctx.get("/ads/api/cut/inspect?" + new URLSearchParams({ name, id: shot.id, rev: p.rev }));
        const previous = shots[i-1];
        const join = previous?.scene === shot.scene ? joinNote(byId.get(previous.id), check, limits) : null;
        byId.set(shot.id, check);
        const changes = castChanges(previous,shot,p.library,S.data.names);
        scan.results.push({ shot, previous, check, join, changes, tips:suggestions(check,join), flags: changes.length > 0 || !check.measured || !check.edges || join?.warn || check.lines.some(l => l.level === "warn") });
      } catch (e) {
        scan.message = e.message; scan.stale = e.status === 409; break;
      }
    }
    scan.running = false;
    if (S.filmCheck === scan) {
      if (S.page === "director" && S.directorTab === "Assistant" && S.root?.isConnected) ctx.renderWork();
      else (scan.paint || paint)();
    }
  }
  if (S.filmCheck) S.filmCheck.paint = paint;
  paint();
  return area;
}
