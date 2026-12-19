// Run gate for the App Mode workflow. Pure function, no DOM.
// When a CSRunGate node is present and its box "run_for_real" is not ticked, only the gate and the nodes that
// feed it are sent to ComfyUI: model loaders and samplers are dropped before they can load or run anything.
export function gatePrompt(output) {
  if (!output || typeof output !== "object") return null;
  const gates = Object.keys(output).filter((id) => output[id] && output[id].class_type === "CSRunGate");
  if (!gates.length) return null;
  const armed = gates.every((id) => output[id].inputs && output[id].inputs.run_for_real === true);
  if (armed) return { output, armed: true, dropped: [] };
  const keep = new Set();
  const stack = [...gates];
  while (stack.length) {
    const id = stack.pop();
    if (keep.has(id) || !output[id]) continue;
    keep.add(id);
    for (const v of Object.values(output[id].inputs || {})) {
      if (Array.isArray(v) && v.length === 2 && output[String(v[0])]) stack.push(String(v[0]));
    }
  }
  const out = {};
  for (const id of Object.keys(output)) if (keep.has(id)) out[id] = output[id];
  return { output: out, armed: false, dropped: Object.keys(output).filter((id) => !keep.has(id)) };
}
