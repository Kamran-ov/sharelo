/** The only script of the landing page (085): "Try the demo". It must not import from the app, or the app would be loaded. */
const buttons = [...document.querySelectorAll<HTMLButtonElement>("[data-start-demo]")];
const problems = [...document.querySelectorAll<HTMLElement>("[data-demo-problem]")];
const label = buttons[0]?.textContent ?? "";

function show(busy: boolean, problem: string): void {
  for (const b of buttons) {
    b.disabled = busy;
    b.textContent = busy ? "Preparing the demo…" : label;
  }
  for (const p of problems) {
    p.hidden = problem === "";
    p.textContent = problem;
  }
}

async function start(): Promise<void> {
  show(true, "");
  try {
    const token = /(?:^|; )csrftoken=([^;]*)/.exec(document.cookie)?.[1] ?? "";
    const res = await fetch("/demo/api/demo/start", { method: "POST", headers: { "X-CSRFToken": token } });
    const body = (await res.json()) as { group_id?: number | null; code?: string; detail?: string };
    if (!res.ok) return show(false, body.code === "demo_full" && body.detail ? body.detail.replace(/^\w+: /, "") : "The demo did not start. Please try again in a minute.");
    window.location.assign(body.group_id ? `/demo/g/${body.group_id}/expenses` : "/demo/groups");
  } catch {
    show(false, "Cannot reach the server. Check your connection and try again.");
  }
}

buttons.forEach((b) => b.addEventListener("click", () => void start()));
// Back from the demo, some browsers show the page as it was left: with its buttons off.
window.addEventListener("pageshow", (e) => e.persisted && show(false, ""));
