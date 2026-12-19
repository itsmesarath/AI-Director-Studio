// Undo / redo for the whole project (50 steps). Pure, no DOM (tested with node --test).
// Every change in the app goes through dirty(); the app calls record() a moment later with the
// project as JSON text. Identical states are ignored, so typing in one field is one step per pause.
export const LIMIT = 50;

export function createHistory(limit = LIMIT) {
  let undo = [], redo = [], current = null, labels = { undo: [], redo: [] };
  return {
    reset(json) { undo = []; redo = []; labels = { undo: [], redo: [] }; current = json ?? null; },
    current: () => current,
    record(json, label = "change") {
      if (json === current) return false;
      if (current !== null) {
        undo.push(current); labels.undo.push(label);
        if (undo.length > limit) { undo.shift(); labels.undo.shift(); }
      }
      current = json; redo = []; labels.redo = [];
      return true;
    },
    undo() {
      if (!undo.length) return null;
      redo.push(current); labels.redo.push(labels.undo[labels.undo.length - 1]);
      current = undo.pop(); labels.undo.pop();
      return current;
    },
    redo() {
      if (!redo.length) return null;
      undo.push(current); labels.undo.push(labels.redo[labels.redo.length - 1]);
      current = redo.pop(); labels.redo.pop();
      return current;
    },
    canUndo: () => undo.length > 0,
    canRedo: () => redo.length > 0,
    sizes: () => ({ undo: undo.length, redo: redo.length }),
    nextUndoLabel: () => labels.undo[labels.undo.length - 1] || "",
    nextRedoLabel: () => labels.redo[labels.redo.length - 1] || "",
  };
}

// The project as text for history (keys starting with "_" are server-side only).
export function snapshotText(p) {
  return JSON.stringify(p, (k, v) => (k && k[0] === "_" ? undefined : v));
}
