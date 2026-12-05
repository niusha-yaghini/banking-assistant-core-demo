"use strict";

const byId = (id) => document.getElementById(id);
const log = byId("v2-log");
const form = byId("v2-form");
const input = byId("v2-message");
const send = byId("v2-send");
const reset = byId("v2-reset");
const statusNode = byId("v2-status");
const discover = byId("v2-readiness");
const sections = new Map();
let busy = false;
let ready = false;
let session = null;
let attemptedId = null;
let configuration = null;
let bankingSnapshot = null;
let bankLoad = null;
const bankRefresh = byId("v2-bank-refresh");
const bankStatus = byId("v2-bank-status");
const bankContent = byId("v2-bank-content");
const { node, detail, empty } = studioViews;
const inspector = byId("v2-sections");
const primary = new Map();
const addPrimary = (key, label, open = false) => {
  const body = node("div");
  primary.set(key, body);
  inspector.append(detail(label, body, open));
};
addPrimary("overview", "Request Overview", true);
addPrimary("calls", "Selected Tool Calls", true);
addPrimary("inputs", "Model Inputs");
addPrimary("prompt", "System Prompt");
addPrimary("configuration", "Effective Configuration");

const definitions = [
  ["config", "Configuration"], ["context", "Logical Context — Model-facing"],
  ["request", "LLM Input — Before Inference"], ["response", "LLM Output — After Inference"],
  ["intelligence", "Adapted Intelligence Output"], ["validation", "Validation and Dispatch"],
  ["tools", "Tool Results"], ["stored_tools", "Complete stored Tools History — Current Session"], ["before", "Agent State — Before"],
  ["after", "Agent State — Committed by Attempt"], ["current", "Agent State — Current"],
  ["confirmation", "Confirmation"], ["bank", "Banking State"],
  ["final", "Final Response"], ["metadata", "Metadata"],
];
for (const [key, label] of definitions) {
  const details = document.createElement("details");
  const title = document.createElement("summary");
  title.textContent = label;
  const output = document.createElement("pre");
  output.tabIndex = 0;
  if (key === "request" || key === "response") {
    const copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "Copy Exact Body";
    copy.disabled = true;
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(sections.get(key).exact); }
      catch { statusNode.textContent = "Clipboard unavailable."; }
    });
    details.append(title, copy, output);
    sections.set(key, { output, copy });
  } else {
    details.append(title, output);
    sections.set(key, { output });
  }
  sections.get(key).details = details;
  if (key === "request" || key === "response") inspector.append(details);
}
addPrimary("state", "Agent State Summary");
const advanced = node("div");
for (const [key, part] of sections) {
  if (key !== "request" && key !== "response") advanced.append(part.details);
}
inspector.append(detail("Advanced Diagnostics", advanced));
const summaries = (key, content) => primary.get(key).replaceChildren(content);

for (const button of document.querySelectorAll("[data-panel]")) {
  button.addEventListener("click", () => {
    const panel = byId(button.dataset.panel);
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", String(!panel.hidden));
  });
}

const messages = {
  disabled: "V2 disabled. Set NIUSHA_V2_ENABLED=true and restart to enable it.",
  invalid_model: "NIUSHA_V2_MODEL must be an explicit installed Ollama model tag.",
  V2_INVALID_MODEL: "NIUSHA_V2_MODEL must be an explicit installed Ollama model tag.",
  invalid_base_url: "NIUSHA_V2_BASE_URL must be a loopback or approved internal Ollama origin.",
  invalid_input_profile: "NIUSHA_V2_INPUT_PROFILE must be full, no_history, or compact.",
  invalid_max_tokens: "NIUSHA_V2_MAX_TOKENS must be a decimal integer from 1 to 2147483647.",
  V2_INVALID_MAX_TOKENS: "NIUSHA_V2_MAX_TOKENS must be a decimal integer from 1 to 2147483647.",
  V2_INVALID_INPUT_PROFILE: "NIUSHA_V2_INPUT_PROFILE must be full, no_history, or compact.",
  V2_INVALID_BASE_URL: "NIUSHA_V2_BASE_URL must be a loopback or approved internal Ollama origin.",
  V2_PERSIAN_TEXT_UNAVAILABLE: "V2 requires Hazm 0.12.1 and its packaged linguistic resources.",
  persian_text_unavailable: "V2 requires Hazm 0.12.1 and its packaged linguistic resources.",
  configured: "V2 configured. Check advertised readiness before sending messages.",
  advertised_ready: "Native tools advertised. Local behavior is unverified.",
  provider_unavailable: "Ollama is unavailable.",
  model_unavailable: "The configured Ollama model is unavailable.",
  native_tools_unsupported: "The model does not advertise usable native tools.",
  capability_unknown: "The local model capability is unknown.",
  STALE_INTERACTION: "This option or confirmation is stale. Use the current presentation.",
  SENSITIVE_INPUT: "Use synthetic, non-confidential data only.",
  V2_SESSION_UNAVAILABLE: "The V2 session is unavailable. Reload to start a session.",
  OUTCOME_UNAVAILABLE: "The banking outcome is still unavailable.",
  RECONCILIATION_REQUIRED: "Reconcile the unresolved financial operation before resetting.",
};

async function api(path, options = {}) {
  const response = await fetch("/api/v2/" + path, { cache: "no-store", ...options });
  const body = await response.json();
  if (!response.ok) throw new Error(messages[body.detail] || (typeof body.detail === "string" ? body.detail : "Request failed."));
  return body;
}

function post(path, body) {
  return api(path, { method: "POST", ...(body ? { headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) } : {}) });
}

function data(key, value) {
  sections.get(key).output.textContent = value == null ? "Unavailable for this attempt." : JSON.stringify(value, null, 2);
}

const captureStatus = {
  withheld_sensitive_destination: "Response capture withheld because the model proposed a potentially private destination number.",
  disabled: "Exact raw capture is disabled.",
  oversized: "The complete body exceeded the capture limit.",
  expired: "The exact body expired from the retention window.",
  provider_body_unavailable: "No body was available for this attempt.",
  no_inference: "Reconciliation did not invoke the model.",
  non_utf8: "The exact body is unavailable as UTF-8 text.",
  nonlocal_response: "The body was withheld because Ollama reported a cloud-delegated model.",
};

function raw(key, capture) {
  const part = sections.get(key);
  part.exact = capture?.status === "exact" ? capture.text : null;
  part.copy.disabled = part.exact === null;
  part.output.textContent = part.exact ?? (captureStatus[capture?.status] || "No body for this attempt.")
    + (capture?.error ? " (" + capture.error + ")" : "");
}

function renderState() {
  if (!session) return;
  data("current", session.state);
  const actions = new Map();
  for (const action of session.actions) {
    if (!actions.has(action.assistant_message_id)) actions.set(action.assistant_message_id, []);
    actions.get(action.assistant_message_id).push(action);
  }
  log.replaceChildren();
  for (const record of session.chat) {
    const row = document.createElement("article");
    row.className = "message"; row.dataset.role = record.role;
    const text = document.createElement("p");
    text.textContent = record.content;
    text.dir = "auto";
    row.append(text);
    for (const action of actions.get(record.message_id) || []) {
      const group = document.createElement("div");
      group.className = "actions";
      const label = document.createElement("small");
      label.textContent = "کار " + action.task_id + " · " + action.field;
      label.dir = "ltr";
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.turnAction = "true";
      button.textContent = action.text;
      button.addEventListener("click", () => submit(action.text, action.action));
      group.append(label, button);
      row.append(group);
    }
    log.append(row);
  }
  if (!session.chat.length) log.append(empty("هنوز پیامی ثبت نشده است."));
  for (const task of session.state.tasks) {
    if (!["EXECUTING", "RECONCILIATION_REQUIRED"].includes(task.status)) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.turnAction = "true";
    button.textContent = "بررسی نتیجهٔ نامشخص · " + task.task_id;
    button.addEventListener("click", () => perform(async () => {
      try {
        session = await post("reconcile", { task_id: task.task_id });
        renderState();
      } finally {
        await renderInspection();
      }
      await refreshBank();
      return "Banking outcome: " + session.outcome.status;
    }));
    log.append(button);
  }
  updateControls();
  log.scrollTop = log.scrollHeight;
}

function renderReadiness(readiness) {
  const badge = byId("v2-capability");
  badge.textContent = (readiness.status || "unavailable").replaceAll("_", " ");
  badge.dataset.tone = readiness.status === "advertised_ready" ? "good" : "";
  badge.title = messages[readiness.status] ?? badge.textContent;
}

function renderPrimary(trace, transport) {
  summaries("overview", studioViews.overview(trace));
  summaries("calls", studioViews.calls(trace));
  summaries("inputs", studioViews.inputs(trace?.stages.logical_context));
  summaries("configuration", studioViews.configuration(configuration, trace, transport?.request));
  const prompt = trace?.stages.llm_request?.messages?.find((message) => message.role === "system");
  const promptView = node("div");
  if (prompt) {
    const copy = node("button", "Copy System Prompt");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(prompt.content); }
      catch { statusNode.textContent = "Clipboard unavailable."; }
    });
    promptView.append(node("p", trace.stages.prompt_version ?? "Version unavailable"), copy, node("pre", prompt.content));
  } else promptView.append(empty("No system prompt recorded for this attempt."));
  summaries("prompt", promptView);
  const state = node("div");
  state.append(detail("Before selected attempt", studioViews.tasks(trace?.state_before)),
    detail("Committed by selected attempt", studioViews.tasks(trace?.committed_state, trace?.state_before)),
    detail("Current committed state", studioViews.tasks(session?.state), true));
  summaries("state", state);
}

function setSession(snapshot) {
  if (typeof snapshot?.session_id !== "string" || !snapshot.session_id.trim()
      || !Array.isArray(snapshot.chat) || !Array.isArray(snapshot.actions) || !Array.isArray(snapshot.state?.tasks)) {
    throw new Error("Invalid V2 session response.");
  }
  session = snapshot;
  updateControls();
}

function validateBanking(snapshot) {
  const lists = ["accounts", "cards", "recipients", "loans", "installments", "transactions", "execution_status"];
  if (typeof snapshot?.customer?.customer_id !== "string" || typeof snapshot.customer.name !== "string"
      || lists.some((key) => !Array.isArray(snapshot[key])
        || snapshot[key].some((record) => record === null || typeof record !== "object" || Array.isArray(record)))
      || snapshot.transactions.some((record) => typeof record.operation?.arguments?.tool !== "string")) {
    throw new Error("Invalid banking response.");
  }
}

async function refreshBank() {
  // Track the active fetch separately from conversation and Inspector work.
  const load = { sessionId: session.session_id };
  bankLoad = load;
  bankStatus.textContent = "Refreshing current banking state…";
  updateControls();
  try {
    const snapshot = await api("banking");
    if (bankLoad !== load || session.session_id !== load.sessionId) return;
    validateBanking(snapshot);
    const view = studioViews.banking(snapshot);
    const previous = bankingSnapshot;
    const changes = previous ? [
      ["accounts", "Account balances", "account_id", "balance_rial"],
      ["loans", "Loan debt", "loan_id", "remaining_debt_rial"],
      ["installments", "Installment statuses", "installment_id", "status"],
      ["transactions", "Ledger entries", "transaction_id", "status"],
    ].filter(([key, , id, field]) => {
      const values = new Map(previous[key].map((item) => [item[id], item[field]]));
      return values.size !== snapshot[key].length || snapshot[key].some((item) => values.get(item[id]) !== item[field]);
    }).map(([, label]) => label) : [];
    bankContent.replaceChildren(view);
    data("bank", snapshot);
    bankingSnapshot = snapshot;
    bankStatus.textContent = "Current synthetic banking state · " + new Date().toLocaleTimeString()
      + (changes.length ? " · Observed snapshot changes: " + changes.join(", ") : "");
  } catch (error) {
    if (bankLoad === load && session.session_id === load.sessionId) {
      bankStatus.textContent = (bankContent.childNodes.length ? "Snapshot may be stale · " : "Banking data unavailable · ") + error.message;
    }
  } finally {
    if (bankLoad === load) {
      bankLoad = null;
      updateControls();
    }
  }
}

async function renderInspection(requestId = null) {
  let inspection = { trace: null };
  if (requestId) {
    try { inspection = await api("trace?request_id=" + encodeURIComponent(requestId)); }
    catch (error) { if (error.message !== "TRACE_UNAVAILABLE") throw error; }
  } else {
    inspection = await api("trace");
  }
  const trace = inspection.trace;
  attemptedId = requestId || trace?.request_id || null;
  byId("v2-correlation").textContent =
    "Session " + session.session_id + " · Attempt " + (attemptedId ?? "—")
    + " · Latest committed " + (session.latest_committed_request_id ?? "—");
  const original = trace?.stages.reconciliation?.confirmation_request_id;
  if (original || requestId) {
    const navigation = document.createElement("button");
    navigation.type = "button";
    navigation.textContent = original ? "View original confirmation" : "View latest attempt";
    navigation.addEventListener("click", () => perform(async () => {
      await renderInspection(original ?? null);
      return original ? "Original confirmation attempt" : "Latest attempt";
    }));
    byId("v2-correlation").append(" ", navigation);
  }
  raw("request", inspection.transport?.request);
  raw("response", inspection.transport?.response);
  data("context", trace?.stages.logical_context);
  data("intelligence", trace?.intelligence_output);
  data("validation", trace ? {
    preflight: trace.stages.preflight,
    tool_records: trace.tool_records,
    workflows: Object.fromEntries(Object.entries(trace.stages).filter(([key]) => key.startsWith("workflow_"))),
  } : null);
  data("tools", trace?.tool_records);
  data("stored_tools", inspection.stored_tools_history);
  data("before", trace?.state_before);
  data("after", trace?.committed_state);
  data("confirmation", trace ? {
    tasks: (trace.committed_state ?? trace.state_before)?.tasks.filter((task) => task.confirmation),
    approval: trace.stages.approval, financial_attempt: trace.stages.financial_attempt,
    financial_outcome: trace.stages.financial_outcome, reconciliation: trace.stages.reconciliation,
    confirmation_diagnostics: trace.stages.confirmation_diagnostics,
    final_agent_state_publication: trace.stages.final_agent_state_publication,
    published_financial_tasks: trace.committed_state?.tasks.filter((task) =>
      task.task_id === trace.stages.reconciliation?.task_id ||
      Object.values(trace.stages.confirmation_diagnostics ?? {}).some((call) => call.task_id === task.task_id)
    ).map((task) => ({ task_id: task.task_id, revision: task.revision, status: task.status })),
  } : null);
  data("final", trace?.response);
  data("metadata", trace ? { provider: trace.intelligence_output?.metadata,
    prompt_version: trace.stages.prompt_version, inference_invocations: trace.stages.inference_invocations,
    runtime_duration_ms: trace.stages.runtime_duration_ms,
    error: trace.error } : null);
  renderPrimary(trace, inspection.transport);
}

function updateControls() {
  input.disabled = busy || !ready || !session;
  send.disabled = input.disabled;
  reset.disabled = busy || !session;
  discover.disabled = busy;
  bankRefresh.disabled = !session || bankLoad !== null;
  for (const button of log.querySelectorAll("[data-turn-action]")) button.disabled = busy || !ready;
}

async function perform(operation, loading = "Loading…") {
  if (busy) return;
  busy = true;
  updateControls();
  statusNode.textContent = loading;
  statusNode.classList.remove("error-text");
  try { statusNode.textContent = await operation(); }
  catch (error) { statusNode.textContent = error.message; statusNode.classList.add("error-text"); }
  finally { busy = false; updateControls(); }
}

async function submit(message, action) {
  if (!message.trim() || !ready) return;
  return perform(async () => {
    const request = { request_id: crypto.randomUUID(), message, ...(action ? { action } : {}) };
    for (const key of ["request", "response"]) raw(key);
    for (const key of ["context", "intelligence", "validation", "tools", "stored_tools", "before", "after", "confirmation", "final", "metadata"]) data(key, null);
    renderPrimary(null);
    byId("v2-correlation").textContent = "Attempt " + request.request_id;
    try {
      session = await post("messages", request);
    } catch (error) {
      const [inspection] = await Promise.allSettled([renderInspection(request.request_id), refreshBank()]);
      if (inspection.status === "rejected") {
        throw new Error(error.message + " · Inspector: " + inspection.reason.message);
      }
      throw error;
    }
    if (!action) input.value = "";
    renderState();
    const [inspection] = await Promise.allSettled([renderInspection(request.request_id), refreshBank()]);
    const result = session.response.error?.message ?? "Ready";
    if (session.response.error) statusNode.classList.add("error-text");
    return inspection.status === "rejected" ? result + " · Inspector: " + inspection.reason.message : result;
  }, "Inference in progress…");
}

form.addEventListener("submit", (event) => { event.preventDefault(); submit(input.value); });
reset.addEventListener("click", () => perform(async () => {
  setSession(await post("reset"));
  input.value = "";
  renderState();
  await Promise.all([renderInspection(), refreshBank()]);
  return "Conversation reset. Synthetic banking data retained.";
}));

discover.addEventListener("click", () => perform(async () => {
  const result = await post("readiness?refresh=true");
  ready = result.status === "advertised_ready";
  renderReadiness(result);
  if (session) {
    configuration = await api("configuration");
    data("config", configuration);
    await renderInspection(attemptedId);
  }
  return messages[result.status] || result.status;
}, "Checking advertised capability…"));

perform(async () => {
  let state;
  try {
    state = await api("readiness");
    renderReadiness(state);
    if (["disabled", "invalid_model", "invalid_base_url", "invalid_input_profile", "invalid_max_tokens", "persian_text_unavailable"]
      .includes(state.status)) {
      bankStatus.textContent = messages[state.status];
      return messages[state.status];
    }
    ready = state.status === "advertised_ready";
    setSession(await post("session"));
  } catch (error) {
    bankStatus.textContent = "Session unavailable · " + error.message;
    throw error;
  }
  const banking = refreshBank();
  const [inspection] = await Promise.allSettled([initializeInspection(), banking]);
  if (inspection.status === "rejected") throw inspection.reason;
  return messages[state.status] || state.status;
});

async function initializeInspection() {
  renderState();
  configuration = await api("configuration");
  byId("v2-model").textContent = configuration.settings.model;
  byId("v2-provider").textContent = configuration.provider + " · Native Tool Calling";
  data("config", configuration);
  await renderInspection();
}

bankRefresh.addEventListener("click", () => {
  if (session && !bankLoad) void refreshBank();
});
renderPrimary(null);

