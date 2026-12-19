// AI Director Studio inside ComfyUI: one button that opens the app over the page. The app's code loads only when
// it is opened. Opening it never queues, saves or generates. ?ads=1 (and &adsproj=name) opens it on load.
import { app } from "../../scripts/app.js";

async function openStudio(project) {
  const m = await import("./ads/main.js");
  return m.open({ embedded: true, project });
}

app.registerExtension({
  name: "AIDirectorStudio.App",
  async setup() {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = "AI Director Studio";
    b.title = "Open AI Director Studio";
    Object.assign(b.style, { position: "fixed", right: "16px", bottom: "60px", zIndex: 1500, background: "#11141b", color: "#eef1f6",
      border: "1px solid rgba(255,255,255,.16)", borderRadius: "999px", padding: "8px 14px", cursor: "pointer", font: '600 13px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif' });
    b.addEventListener("click", () => openStudio());
    document.body.append(b);
    const q = new URLSearchParams(location.search);
    if (q.get("ads")) setTimeout(() => openStudio(q.get("adsproj") || undefined), 1200);
  },
});
