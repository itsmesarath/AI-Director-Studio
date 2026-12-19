import test from "node:test";
import assert from "node:assert/strict";
import {install} from "./ads_dom.mjs";

function data(name, rev = 1) {
  const count = {of:0, done:0};
  return {ok:true, project:{name, title:name, rev, library:{}, shots:{}, text:{}, scenes:[], settings:{}, aspect:"16:9"},
    summary:{left:0, library:count, clips:count, stills:count}, names:{}, next:[], script:""};
}

async function setup(t, answer) {
  install(c => answer(c) ?? {ok:true, projects:[], runs:[], studio_bin:0});
  const {open} = await import("../../web/ads/main.js");
  const api = await open();
  t.after(() => { if (api.S.root) api.close(); });
  return api;
}

test("a slow first selection cannot replace a newer project", async t => {
  const first = Promise.withResolvers();
  const api = await setup(t, ({path,query}) => {
    if (path === "/ads/api/project") return query.name === "A" ? first.promise : data("B");
  });
  const a = api.openProject("A");
  await api.openProject("B");
  assert.equal(api.S.name,"B");
  first.resolve(data("A"));
  await a;
  assert.equal(api.S.name,"B");
  assert.equal(api.S.data.project.name,"B");
});

test("returning to Projects while a project opens cancels navigation", async t => {
  const reply = Promise.withResolvers();
  const api = await setup(t, ({path}) => path === "/ads/api/project" ? reply.promise : undefined);
  const a = api.openProject("A");
  await api.go("projects");
  reply.resolve(data("A"));
  await a;
  assert.equal(api.S.view,"projects");
  assert.equal(api.S.data,null);
});

test("a delayed refresh cannot roll back a newer revision", async t => {
  const older = Promise.withResolvers();
  let i=0;
  const api = await setup(t, ({path}) => path === "/ads/api/project"
    ? [data("A"),older.promise,data("A",3)][i++] : undefined);
  await api.openProject("A");
  const a = api.ctx.reload();
  await api.ctx.reload();
  older.resolve(data("A",2));
  await a;
  assert.equal(api.S.data.project.rev,3);
});

test("closing the Studio discards a pending open", async t => {
  const reply=Promise.withResolvers();
  const api=await setup(t, ({path}) => path === "/ads/api/project" ? reply.promise : undefined);
  const a=api.openProject("A");
  api.close();
  reply.resolve(data("A"));
  await a;
  assert.equal(api.S.root,null);
  assert.equal(api.S.data,null);
});

test("a delayed refresh cannot revive a finished job at the same revision", async t => {
  const pending = Promise.withResolvers();
  let i = 0;
  const api = await setup(t, ({path}) => path === "/ads/api/project"
    ? [data("A"),pending.promise,{...data("A"),planning:false}][i++] : undefined);
  await api.openProject("A");
  const old = api.ctx.reload();
  await api.ctx.reload();
  pending.resolve({...data("A"),planning:true});
  await old;
  assert.equal(api.S.data.planning,false);
});

test("late run history belongs to its original film", async t => {
  const pending = Promise.withResolvers(), requested = Promise.withResolvers();
  const api = await setup(t, ({path,query}) => {
    if (path === "/ads/api/project") return data(query.name);
    if (path === "/ads/api/runs" && query.name === "A") {
      requested.resolve();
      return pending.promise;
    }
  });
  const a = api.openProject("A");
  await requested.promise;
  await api.openProject("B");
  pending.resolve({ok:true,runs:[{id:"old",status:"done"}]});
  await a;
  assert.equal(api.S.name,"B");
  assert.deepEqual(api.S.runs,[]);
});

test("reopening the same name invalidates the previous visit's reads", async t => {
  const pending = Promise.withResolvers();
  let i = 0;
  const api = await setup(t, ({path}) => path === "/ads/api/project"
    ? [data("A"),pending.promise,data("A",2)][i++] : undefined);
  await api.openProject("A");
  const refresh = api.ctx.reload();
  await api.go("projects");
  await api.openProject("A");
  pending.resolve(data("A",8));
  await refresh;
  assert.equal(api.S.data.project.rev,2);
});

test("old polling cannot populate a reopened film", async t => {
  const pending = Promise.withResolvers();
  const api = await setup(t, ({path}) => {
    if (path === "/ads/api/project") return data("A");
    if (path === "/ads/api/runs/sync") return pending.promise;
  });
  await api.openProject("A");
  api.S.asked = true;
  const poll = api.sync();
  await api.openProject("A");
  api.S.asked = true;
  pending.resolve({ok:true,runs:[{id:"old",status:"done"}]});
  await poll;
  assert.equal(api.S.asked,true);
  assert.deepEqual(api.S.runs,[]);
});
