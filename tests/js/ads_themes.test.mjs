import test from "node:test";
import assert from "node:assert/strict";
import { designs, savedDesign, applyDesign, horizontal } from "../../web/ads/themes.js";

test("all ten layouts select the right navigation and light level",()=>{
  assert.equal(new Set(designs.map(d=>d.id)).size,10);
  const props=new Map();
  const S={root:{setAttribute:(k,v)=>props.set(k,v)},page:"studio",data:{project:{scenes:[{}]}}};
  for(const d of designs) {
    applyDesign(S,d);
    assert.equal(props.get("data-design"),d.id);
    assert.equal(props.get("data-layout"),d.layout);
    assert.equal(props.get("data-theme"),["paper","dossier","gallery"].includes(d.id)?"paper":"dark");
    assert.equal(horizontal(S),["paper","tide","spotlight","nocturne"].includes(d.id));
  }
});
test("read the saved preference or use the legacy light setting",()=>{
  const storage=new Map();
  const old=Object.getOwnPropertyDescriptor(globalThis,"localStorage");
  try {
    Object.defineProperty(globalThis,"localStorage",{configurable:true,value:{getItem:k=>storage.get(k)}});
    assert.equal(savedDesign().id,"ember");
    storage.set("ads.lights","on");
    assert.equal(savedDesign().id,"paper");
    for (const theme of designs) {
      storage.set("ads.design",theme.id);
      assert.equal(savedDesign(),theme);
    }
    storage.set("ads.design","invalid");
    assert.equal(savedDesign().id,"paper");
    Object.defineProperty(globalThis,"localStorage",{configurable:true,get(){throw new Error("storage unavailable");}});
    assert.equal(savedDesign().id,"ember");
  } finally {
    if(old) Object.defineProperty(globalThis,"localStorage",old);
    else delete globalThis.localStorage;
  }
});
