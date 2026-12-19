// The same deterministic plate-space layers drive the small preview and full-size draft.
import { wetLight, ripples } from "./set_surfaces.js";
export const freshLook = () => ({
  exposure: 0, warmth: 0, mist: 0, rain: 0, wind: 0,
  warm: { x: 28, y: 40, power: 0, radius: 48 },
  cool: { x: 78, y: 25, power: 0, radius: 62 },
});
export const presets = {
  "Original": {},
  "After rain": { exposure: -10, warmth: -22, mist: 24, warm: 36 },
  "Monsoon": { exposure: -33, warmth: -38, mist: 36, rain: 72, wind: 24, cool: 25 },
  "Blue hour": { exposure: -67, warmth: -56, mist: 10, warm: 78, cool: 23 },
  "First light": { exposure: 6, warmth: 38, mist: 18, warm: 50 },
};
export function preset(name, prior) {
  const s = freshLook();
  if (prior.depth) s.depth=prior.depth;
  for (const [k,v] of Object.entries(presets[name])) {
    if (k === "warm" || k === "cool") s[k] = { ...prior[k], power: v };
    else s[k] = v;
  }
  return s;
}
export function shotIds(project, id) {
  return project.scenes.flatMap(sc => sc.shots).filter(sid =>
    project.shots[sid]?.uses?.some(u => u.role === "place" && u.item === id));
}
export function crop(ratio, zoom, pan, tilt) {
  const w = Math.min(1, 1 / ratio) / zoom, h = Math.min(1, ratio) / zoom;
  return [(1-w) * pan / 100, (1-h) * tilt / 100, w, h].map(v => +v.toFixed(4));
}
export function camera(ratio, frame) {
  if (!frame) return { zoom: 1, pan: 50, tilt: 50 };
  const [x,y,w,h] = frame;
  const pos = (a,b) => b >= .9999 ? 50 : Math.min(100, Math.max(0, 100 * a/(1-b)));
  return { zoom: Math.min(10, Math.max(1, Math.min(1, 1/ratio) / w)), pan: pos(x,w), tilt: pos(y,h) };
}

const layers = new WeakMap();
export function paint(canvas, image, s, time = 0, field = null, atlas = null) {
  const c = canvas.getContext("2d"), W = canvas.width, H = canvas.height, D = Math.min(W,H);
  const masks = s.depth && field?.digest === s.depth.digest ? field.masks(s,atlas) : null;
  let layer;
  if (masks) {
    layer=layers.get(canvas);
    if (!layer) { layer=document.createElement("canvas"); layers.set(canvas,layer); }
    if (layer.width!==W || layer.height!==H) { layer.width=W; layer.height=H; }
  }
  function effect(mask, blend, fn) {
    const target=layer ? layer.getContext("2d") : c;
    target.save();
    if (layer) target.clearRect(0,0,W,H);
    else target.globalCompositeOperation=blend;
    fn(target);
    if (layer) {
      target.globalAlpha=1;
      target.globalCompositeOperation="destination-in";
      target.drawImage(mask,0,0,W,H);
      c.save();
      c.globalCompositeOperation=blend; c.globalAlpha=1;
      c.drawImage(layer,0,0);
      c.restore();
    }
    target.restore();
  }
  c.save();
  c.clearRect(0,0,W,H);
  c.filter = s.exposure ? "brightness(" + (2 ** (s.exposure/70)) + ")" : "none";
  c.drawImage(image, 0,0,W,H);
  c.filter = "none";
  if (s.warmth) {
    c.globalCompositeOperation = "overlay";
    c.globalAlpha = Math.abs(s.warmth) / 135;
    c.fillStyle = s.warmth > 0 ? "#ffaf5e" : "#438acb";
    c.fillRect(0,0,W,H);
  }
  for (const [key, color] of [["warm","255,174,75"],["cool","135,195,255"]]) {
    const lamp = s[key];
    if (!lamp.power) continue;
    const x = lamp.x * W/100, y = lamp.y * H/100, r = lamp.radius * D/100;
    const g = c.createRadialGradient(x,y,0,x,y,r);
    for (const [pos,alpha] of [[0,1],[.12,.8],[.4,.33],[1,0]]) g.addColorStop(pos, "rgba("+color+","+alpha+")");
    effect(masks?.light(key),"screen",out=>{
      out.globalAlpha = lamp.power/100;
      out.fillStyle = g;
      out.fillRect(x-r,y-r,2*r,2*r);
    });
  }
  if (masks?.scene) {
    if (s.warm.power) effect(masks.glow(),"screen",out=>{
      out.globalAlpha=s.warm.power/100;out.fillStyle="#ffbb65";out.fillRect(0,0,W,H);
    });
    if (s.rain && (s.warm.power || s.cool.power)) effect(masks.wet(),"screen",out=>wetLight(out,W,H,s));
    if (s.rain && masks.scene.water.length) effect(masks.water(),"screen",out=>ripples(out,W,H,s,time,masks.scene));
  }
  if (s.mist) {
    const g = c.createLinearGradient(0,0,0,H);
    g.addColorStop(0,"#c6d3dc99"); g.addColorStop(.46,"#cfdae2"); g.addColorStop(1,"#d1dae400");
    effect(masks?.mist(),"source-over",out=>{
      out.globalAlpha = s.mist/135;
      out.fillStyle = g;
      out.fillRect(0,0,W,H);
    });
  }
  if (s.rain) {
    // All coordinates are normalized to the plate. A camera crop never re-rolls the weather.
    let seed = 1983;
    const rnd = () => ((seed = Math.imul(1664525, seed) + 1013904223 >>> 0) / 4294967296);
    const bands=masks ? [.18,.47,.74,.98] : [1];
    const buckets=bands.map(()=>[]);
    for (let i=0; i < s.rain * 12; i++) {
      const z = rnd(), speed = .3 + z*.65, length = (.011 + z*z*.054)*D;
      const y = ((rnd() + time*speed) % 1 * 1.16 - .08)*H;
      const x = ((rnd() + time*speed*s.wind/250 + 100) % 1 * 1.16 - .08)*W;
      buckets[Math.floor(z*bands.length)].push({x,y,z,length});
    }
    bands.forEach((band,i)=>effect(masks?.rain(band),"source-over",out=>{
      out.strokeStyle = "#e7f6ff";
      for (const {x,y,z,length} of buckets[i]) {
        out.globalAlpha = .12 + .38 * z*z;
        out.lineWidth = D * (.00075 + .0013*z*z);
        out.beginPath(); out.moveTo(x,y); out.lineTo(x + length*s.wind/180,y + length); out.stroke();
      }
    }));
  }
  c.restore();
}
