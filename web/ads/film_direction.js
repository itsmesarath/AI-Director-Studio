// Shared by the proposed plan, the saved Story and Visual development.
// The Studio cut uses 24 displayed frames per second, excluding generated overlap.
import {h} from "./ui.js";

const joinLabel = {
  cut:"Cut", motion:"Carry motion", motion_sound:"Carry motion and sound",
  prev_refs:"Previous frame", references:"References", still_refs:"Still with references",
};

export function sequenceRows(shots) {
  let elapsed=0;
  return shots.map((shot, i) => {
    const start=elapsed;
    elapsed+=Number(shot.length_s ?? shot.seconds);
    const mode=shot.join && shot.join!=="cut" ? shot.join : shot.clip_from;
    const before=shots[i-1];
    return {shot, start, end:elapsed, frames:Math.round(elapsed*24)-Math.round(start*24),
      join:i ? joinLabel[mode] || "Cut" : "Opening",
      previous:before && (before.scene===shot.scene || ["motion","motion_sound","prev_refs"].includes(mode))
        ? before.direction?.exit : ""};
  });
}

const line=(name,value)=>value ? h("div",{cls:"fd-line"},h("span",{cls:"t-meta"},name),h("span",{cls:"t-body"},value)) : null;
const clock=n=>Number(n.toFixed(2))+"s";

export function sequenceView(shots) {
  if (!shots.length) return null;
  const rows=sequenceRows(shots), total=rows.at(-1).end;
  if (!Number.isFinite(total) || total<=0) return null;
  return h("details",{cls:"ads-sequence"},
    h("summary",{},h("strong",{},"Sequence direction"),
      h("span",{cls:"t-meta"},clock(total)+" · "+Math.round(total*24)+" frames at 24 fps")),
    h("p",{cls:"t-meta"},"Planned timing before trims. Expand a shot to review its camera, action and continuity."),
    rows.map(({shot:s,start,end,frames,join,previous})=>{
      const d=s.direction || {};
      return h("details",{cls:"fd-shot"},
        h("summary",{},h("span",{cls:"fd-clock t-mono"},clock(start)+" – "+clock(end)),
          h("strong",{},[s.id,s.title].filter(Boolean).join(" · ")),h("span",{cls:"fd-join"},join)),
        h("div",{cls:"fd-body"},
          line("Length",frames+" frames"),line("Purpose",s.purpose),
          line("Previous exit",previous),line("Landmark",d.landmark),line("Opening",s.opens),
          (s.cuts||[]).map(c=>[
            line("Camera",[c.framing||c.size,c.camera].filter(Boolean).join(" · ")),
            line("At "+clock(start+Number(c.start||0)),c.action),
            (c.moments||[]).map(m=>line("At "+clock(start+Number(m.at)),m.action))
          ]),
          !s.cuts?.length ? line("Action",s.action) : null,
          line("Exit",d.exit),line("Sound",s.sound),line("Music",s.music),line("Check",d.check)));
    }));
}
