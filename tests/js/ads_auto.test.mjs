// AI Director Studio: Plan with AI, Direct every shot and Make all. The wording for what each would do and where it stands.
import test from "node:test";
import assert from "node:assert/strict";
import { costRows, directSummary, directWord, makeAllSummary, lineWord, makeAllLabel, isSheetRow, SHEETS_WHY } from "../../web/ads/auto_logic.js";

test("a cost card names the model, the tokens and the price", () => {
  const card = { model: "claude-opus-5-5", provider_name: "Claude", tokens_in: 21500, tokens_out: 4200, cost: 0.17, price: { in: 4, out: 20, from: "Anthropic's price list as read on 2026-11-03" } };
  assert.deepEqual(costRows(card, "Claude Opus 5.5"), [["Written by", "Claude Opus 5.5 (Claude)"], ["Goes in", "about 21,500 tokens"], ["Comes back", "about 4,200 tokens, the model's thinking included (a guess: it can be more)"],
    ["Costs", "about $0.17 (Anthropic's price list as read on 2026-11-03)"]]);
  assert.equal(costRows({ ...card, cost: null, price: null })[3][1], "not known: type this model's price in Settings to see it");
});

test("what Direct every shot would write", () => {
  // one request a shot since plan section 25, step 6: the still is made from the same words
  assert.equal(directSummary({ shots: 5, no_words: [] }), "5 shots to direct, one request each: the still is made from the same words.");
  assert.equal(directSummary({ prompts: 1, no_words: ["S01", "S02"] }),  // an older server's count
    "1 shot to direct, one request each: the still is made from the same words. 2 shots have no words to direct yet (S01, S02): write what happens first.");
  assert.equal(directSummary({ shots: 0, no_words: ["S01"] }), "Nothing to direct now: every shot that can be directed already has its words, waiting in Edit the shot, put in, or chosen by you. 1 shot has no words to direct yet (S01): write what happens first.");
  assert.equal(directSummary({ shots: 0, no_words: [] }), "Nothing to direct now: every shot that can be directed already has its words, waiting in Edit the shot, put in, or chosen by you.");
});

test("where a directing job stands", () => {
  const job = { status: "running", model: "Claude Opus 5.5", current: "S02", done: 3, total: 5, cost: 0.08, unknown: 0, skipped: [], stopping: false, error: "" };
  assert.equal(directWord(job), "Claude Opus 5.5 is directing S02: 3 of 5 done. About $0.08 so far.");
  assert.equal(directWord({ ...job, stopping: true }), "Claude Opus 5.5 is directing S02: 3 of 5 done. About $0.08 so far. Stopping after this one.");
  assert.equal(directWord({ ...job, status: "done", done: 4, skipped: [{ shot: "S01", why: "x" }] }),
    "Done: 4 shots directed. The words wait in each shot's Edit the shot. Nothing is used until you put them in. It cost about $0.08. 1 shot was left out (S01); each says why.");
  assert.equal(directWord({ ...job, status: "failed", done: 0, cost: 0, error: "S01: Claude says its limit is reached." }),
    "Stopped on an error after 0 of 5: S01: Claude says its limit is reached. Nothing was tried again.");
  assert.equal(directWord({ ...job, status: "stopped", cost: 0 }), "Stopped: 3 of 5 done. Press Direct again to go on from here.");
  assert.equal(directWord(null), "");
});

test("what Make all would make, and what waits", () => {
  const list = [{ id: "A", name: "Forest", ready: true, minutes: 1.2 }, { id: "B", name: "Kesari", ready: true, minutes: 1.4 }, { id: "C", name: "Kesari (traversing)", ready: false, why: "Waits for Forest." }];
  const sum = makeAllSummary(list);
  assert.deepEqual([sum.ready.length, sum.waiting.length], [2, 1]);
  assert.equal(sum.text, "2 pictures, one after another, about 3 minutes. Each arrives as a draft for you to approve. A picture that fails stops the line, and nothing is tried again.");
  assert.equal(makeAllSummary([{ ready: true, minutes: 1.2 }]).text, "1 picture, about 1 minute. It arrives as a draft for you to approve. A picture that fails stops the line, and nothing is tried again.");
  assert.match(makeAllSummary([{ ready: true, minutes: null }]).text, /^1 picture\. It arrives/);
  assert.equal(lineWord({ status: "done", i: 0, items: [{ name: "Forest", state: "made" }] }), "Done: 1 picture made. It is a draft: open it and approve it.");
  assert.match(makeAllSummary([{ ready: true, minutes: 2 }, { ready: true, minutes: null }]).text, /more than 2 minutes/);
  assert.equal(makeAllSummary([list[2]]).text, "No picture can be made right now. Each one below says what it waits for.");
  assert.equal(makeAllSummary([]).text, "Every Library item has a picture already.");
});

test("where the line stands, and the Library's button", () => {
  const line = { status: "running", i: 1, stopping: false, error: "", items: [{ name: "Forest", state: "made" }, { name: "Kesari", state: "making" }, { name: "Lamp", state: "waiting" }] };
  assert.equal(lineWord(line), "Making Kesari: 1 of 3 made.");
  assert.equal(makeAllLabel(line), "Making 2 of 3");
  assert.equal(makeAllLabel(null), "Make all");
  assert.equal(makeAllLabel({ ...line, status: "done" }), "Make all");
  assert.equal(lineWord({ ...line, status: "failed", error: "Kesari: The engine reported an error." }), "Stopped on an error after 1 of 3. Kesari: The engine reported an error.");
  assert.equal(lineWord({ ...line, status: "done", items: line.items.map((i) => ({ ...i, state: "made" })) }), "Done: 3 pictures made. They are drafts: open each one and approve it.");
  assert.equal(lineWord({ ...line, status: "stopped" }), "Stopped: 1 of 3 made.");
});

test("a sheet's row on Make all is known by its id, and the dialog says where the setting is", () => {
  assert.equal(isSheetRow({ id: "sheet:CH_MEERA" }), true);
  assert.equal(isSheetRow({ id: "CH_MEERA" }), false);
  assert.equal(isSheetRow(null), false);
  assert.match(SHEETS_WHY, /Story, The look, the places and the light/);
  assert.doesNotMatch(SHEETS_WHY, /unlock|cinematic|epic/i);
});
