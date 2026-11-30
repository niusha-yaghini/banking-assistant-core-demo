const form = document.querySelector("#message-form");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const retry = document.querySelector("#retry");
const copy = document.querySelector("#copy");
const log = document.querySelector("#conversation-log");
const count = document.querySelector("#message-count");
const statusLine = document.querySelector("#status");
const sections = [...document.querySelectorAll("#context details")];

let sessionId;
let plannerInput;
let busy = false;

function setStatus(text, error = false) {
  statusLine.textContent = text;
  statusLine.dataset.error = error;
}

async function request(path, body) {
  const options = { method: "POST" };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const detail = Array.isArray(error.detail) ? error.detail[0]?.msg : error.detail;
    throw new Error(detail || `Request failed (HTTP ${response.status}).`);
  }
  return response.json();
}

function render(response) {
  sessionId = response.session_id;
  plannerInput = response.planner_input;
  const messages = response.messages.map(({ role, content }) => {
    const bubble = document.createElement("p");
    bubble.className = "message";
    bubble.dataset.role = role;
    bubble.dir = "auto";
    bubble.textContent = content;
    return bubble;
  });
  if (messages.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Send a message to inspect a tool selection.";
    messages.push(empty);
  }
  log.replaceChildren(...messages);
  log.scrollTop = log.scrollHeight;

  const total = response.messages.filter(({ role }) => role === "user").length;
  count.textContent = `${total} ${total === 1 ? "message" : "messages"}`;

  const taskCount = Object.keys(plannerInput.working_state.tasks).length;
  const counters = {
    chat_history: `${plannerInput.chat_history.length} / 3`,
    working_state: `${taskCount} ${taskCount === 1 ? "task" : "tasks"}`,
    tools_catalog: plannerInput.tools_catalog.length,
    tools_history: `${plannerInput.tools_history.length} ${plannerInput.tools_history.length === 1 ? "selection" : "selections"}`,
  };
  for (const section of sections) {
    const field = section.dataset.field;
    const value = plannerInput[field];
    section.querySelector("pre").textContent = JSON.stringify(value, null, 2);
    const badge = section.querySelector(".count");
    badge.hidden = !Object.hasOwn(counters, field);
    badge.textContent = counters[field] ?? "";
  }
  copy.disabled = false;
}

function setBusy(value) {
  busy = value;
  message.disabled = send.disabled = reset.disabled = busy || !sessionId;
  retry.hidden = busy || Boolean(sessionId);
}

async function update(path, pendingText, body) {
  if (busy) return;
  setBusy(true);
  setStatus(pendingText);
  try {
    render(await request(path, body));
    message.value = "";
    setStatus("");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
    if (sessionId) message.focus();
  }
}

function initialize() {
  return update("/api/sessions", "Creating session…");
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!sessionId || busy) return;
  if (!message.value.trim()) {
    setStatus("Enter a message before sending.", true);
    return;
  }
  update(`/api/sessions/${sessionId}/messages`, "Sending message…", { message: message.value });
});

reset.addEventListener("click", () => {
  if (sessionId) update(`/api/sessions/${sessionId}/reset`, "Resetting conversation…");
});
retry.addEventListener("click", initialize);

document.querySelector("#expand").addEventListener("click", () => {
  for (const section of sections) section.open = true;
});
document.querySelector("#collapse").addEventListener("click", () => {
  for (const section of sections) section.open = false;
});
copy.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(JSON.stringify(plannerInput, null, 2));
    setStatus("Planner JSON copied.");
  } catch {
    setStatus("Clipboard access is unavailable.", true);
  }
});

initialize();
