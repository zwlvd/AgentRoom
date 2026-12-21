// Pure checks for a fresh Computer Use observation. This function performs no input.
function verifyAgentRoomTarget(job, observation, filled = false) {
  const tree = observation.accessibility?.tree || "";
  const app = observation.window?.app?.replaceAll("/", "\\").toLowerCase() || "";
  const session = job.session.toLowerCase();
  const root = job.workspace.replaceAll("/", "\\").toLowerCase();
  const fail = reason => { throw new Error("AgentRoom paused: " + reason); };
  if (!/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(session) ||
      !/^[a-f0-9]{32}$/.test(job.delivery) ||
      !job.prompt.startsWith("[AgentRoom AR-" + job.delivery + "]") ||
      job.prompt.includes("\n") || job.prompt.length > 3000) fail("invalid envelope");
  if (/window \(对话框\)|\b(dialog|alertdialog) \(|stop generating|stop response|cancel generation|等待审批|停止生成|正在生成/i.test(tree))
    fail("dialog or active turn");
  const lines = tree.split("\n");
  let fields;
  if (job.client === "cursor") {
    const expected = job.instance.replaceAll("/", "\\").toLowerCase();
    if (expected === "local" || !app.endsWith("\\" + "cursor.exe") || app !== "process:" + expected)
      fail("Cursor instance");
    if (observation.window.title === "Cursor Agents") {
      const tabs = lines.filter(l => l.includes("ID: tabpanel-project-conversations-"));
      const label = "On " + root.split("\\").at(-1);
      if (tabs.length !== 1 || !tabs[0].trimEnd().endsWith("ID: tabpanel-project-conversations-" + session))
        fail("Agents Window conversation ID");
      if (!lines.some(l => l.toLowerCase().trimEnd().endsWith(") " + label.toLowerCase())) ||
          !tree.includes("This PC environment")) fail("Agents Window project or environment");
      fields = lines.filter(l => /^\s*\d+ text field \([^)]+\) \(settable, string\) Prompt(?: Description: Send follow-up)? Value:/.test(l));
    } else {
      if (!lines.some(l => /\d+ group \(/.test(l) && l.toLowerCase().includes(") " + root + "\\")))
        fail("workspace path not independently visible; expand Explorer");
      const ids = lines.filter(l => l.includes("unifieddropdown"));
      if (ids.length !== 1 || !ids[0].includes("ID: f" + session.replaceAll("-", ""))) fail("chat ID");
      fields = lines.filter(l => /^\s*\d+ text field \([^)]+\) \(settable, string\) Value:/.test(l));
      if (!filled && !tree.includes("Plan, Build, / for skills, @ for context")) fail("missing empty placeholder");
    }
  } else if (job.client === "antigravity") {
    if (!app.endsWith("\\antigravity.exe") || job.instance === "local") fail("Antigravity instance");
    const doc = lines.filter(l => l.includes(" document (") && l.includes(" - Antigravity Value: "));
    const url = doc.length === 1 && doc[0].match(/http:\/\/127\.0\.0\.1:\d+\/c\/([a-f0-9-]+)\?project=([a-f0-9-]+)(?: |$)/i);
    if (!url || url[1] !== session || url[2] !== job.instance ||
        !doc[0].toLowerCase().includes(" - " + root.split("\\").at(-1) + " - antigravity value: "))
      fail("project or conversation ID");
    fields = lines.filter(l => /^\s*\d+ combo box .* Message input( Value:|$)/.test(l));
    if (!filled && !tree.includes("Ask anything, @ to mention, / for actions")) fail("missing empty placeholder");
  } else fail("unsupported client");
  if (fields.length !== 1) fail("ambiguous input");
  const value = fields[0].split(" Value: ").slice(1).join(" Value: ");
  if (value !== (filled ? job.prompt : "")) fail("draft changed");
  if (filled && !observation.accessibility.focused_element) fail("focus unknown");
  return { delivery: job.delivery, input: Number(fields[0].trim().split(" ")[0]), filled };
}

if (typeof module !== "undefined") module.exports = verifyAgentRoomTarget;
