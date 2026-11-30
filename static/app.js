const form = document.querySelector("#message-form");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const retry = document.querySelector("#retry");
const copy = document.querySelector("#copy");
const log = document.querySelector("#conversation-log");
const count = document.querySelector("#message-count");
const statusLine = document.querySelector("#status");
const sections = [...document.querySelectorAll("#context > details")];
const accordions = document.querySelectorAll("#context details");

let sessionId;
let plannerInput;
let busy = false;
let pendingRecovery;

function setStatus(text, error = false) {
  statusLine.textContent = text;
  statusLine.dataset.error = error;
}

async function request(path, method, body) {
  const options = { method, cache: "no-store" };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const detail = Array.isArray(error.detail) ? error.detail[0]?.msg : error.detail;
    const failure = new Error(detail || `Request failed (HTTP ${response.status}).`);
    failure.status = response.status;
    throw failure;
  }
  try {
    return await response.json();
  } catch {
    throw new Error("The server returned invalid JSON.");
  }
}

function validateSession(response) {
  const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const isMessage = (value) => isObject(value) && ["user", "assistant"].includes(value.role)
    && typeof value.content === "string";

  if (!isObject(response) || typeof response.session_id !== "string" || !response.session_id
      || (sessionId && response.session_id !== sessionId)
      || !Array.isArray(response.messages) || !response.messages.every(isMessage)) {
    throw new Error("Invalid session response. Expected a session ID and conversation messages.");
  }
  const context = response.planner_input;
  if (!isObject(context) || !isObject(context.state) || !Array.isArray(context.state.tasks)) {
    throw new Error("Incompatible Planner Input. Expected planner_input.state.tasks to be an array. Reload the page if the server was updated.");
  }
  if (Object.keys(context).length !== sections.length
      || sections.some((section) => !Object.hasOwn(context, section.dataset.field))
      || !Array.isArray(context.chat_history) || !context.chat_history.every(isMessage)
      || !Array.isArray(context.tools_catalog) || !Array.isArray(context.tools_history)) {
    throw new Error("Invalid Planner Input. Expected all six context fields.");
  }
  const isHistory = (value) => Array.isArray(value)
    && value.every((record) => isObject(record) && Array.isArray(record.tool_calls));
  if (!isHistory(context.tools_history) || !isHistory(response.full_tools_history)) {
    throw new Error("Incompatible Tools History. Expected a tool_calls array for each request.");
  }
}

function render(response) {
  validateSession(response);
  const context = response.planner_input;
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
  const total = response.messages.filter(({ role }) => role === "user").length;
  const taskCount = context.state.tasks.length;
  const storedHistory = response.full_tools_history;
  const countCalls = (history) => history.reduce((total, record) => total + record.tool_calls.length, 0);
  const counters = {
    chat_history: `${context.chat_history.length} / 3`,
    state: `${taskCount} ${taskCount === 1 ? "task" : "tasks"}`,
    tools_catalog: context.tools_catalog.length,
  };
  for (const section of sections) {
    const field = section.dataset.field;
    const value = context[field];
    section.querySelector("pre").textContent = JSON.stringify(value, null, 2);
    const badge = section.querySelector(":scope > summary .count");
    badge.hidden = !Object.hasOwn(counters, field);
    badge.textContent = counters[field] ?? "";
  }
  document.querySelector("#stored-history").textContent = JSON.stringify(storedHistory, null, 2);
  document.querySelector("#current-calls").textContent = `Tool Calls: ${countCalls(context.tools_history)}`;
  document.querySelector("#stored-count").textContent =
    `Requests: ${storedHistory.length} · Tool Calls: ${countCalls(storedHistory)}`;
  log.replaceChildren(...messages);
  log.scrollTop = log.scrollHeight;
  count.textContent = `${total} ${total === 1 ? "message" : "messages"}`;
  sessionId = response.session_id;
  plannerInput = context;
}

function setBusy(value) {
  busy = value;
  message.disabled = send.disabled = reset.disabled = busy || !sessionId || Boolean(pendingRecovery);
  copy.disabled = busy || !sessionId || Boolean(pendingRecovery);
  retry.hidden = busy || (Boolean(sessionId) && !pendingRecovery);
  retry.textContent = pendingRecovery ? "Reload Session" : "Retry Connection";
}

async function update(path, pendingText, body) {
  if (busy) return;
  setBusy(true);
  setStatus(pendingText);
  try {
    render(await request(path, "POST", body));
    message.value = "";
    setStatus("");
  } catch (error) {
    if (sessionId && error.status !== 422) {
      pendingRecovery = { requestId: plannerInput.user_request?.request_id, body };
      setStatus(`${error.message} Reload the session before sending again.`, true);
    } else {
      setStatus(error.message, true);
    }
  } finally {
    setBusy(false);
    if (sessionId) message.focus();
  }
}

async function reloadSession() {
  if (busy || !pendingRecovery) return;
  setBusy(true);
  setStatus("Reloading session…");
  try {
    const response = await request(`/api/sessions/${sessionId}`, "GET");
    render(response);
    const latest = plannerInput.user_request;
    const submitted = pendingRecovery.body;
    if ((!submitted && !latest) || (submitted && latest
        && latest.request_id !== pendingRecovery.requestId && latest.message === submitted.message)) {
      message.value = "";
    }
    pendingRecovery = undefined;
    setStatus("Session reloaded.");
  } catch (error) {
    if (error.status === 404) {
      sessionId = undefined;
      pendingRecovery = undefined;
      setStatus("This session has expired. Retry Connection to start a new conversation.", true);
    } else {
      setStatus(error.message, true);
    }
  } finally {
    setBusy(false);
  }
}

function initialize() {
  return update("/api/sessions", "Creating session…");
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!sessionId || busy || pendingRecovery) return;
  if (!message.value.trim()) {
    setStatus("Enter a message before sending.", true);
    return;
  }
  update(`/api/sessions/${sessionId}/messages`, "Sending message…", { message: message.value });
});

reset.addEventListener("click", () => {
  if (sessionId && !pendingRecovery) update(`/api/sessions/${sessionId}/reset`, "Resetting conversation…");
});
retry.addEventListener("click", () => pendingRecovery ? reloadSession() : initialize());

document.querySelector("#expand").addEventListener("click", () => {
  for (const section of accordions) section.open = true;
});
document.querySelector("#collapse").addEventListener("click", () => {
  for (const section of accordions) section.open = false;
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
