const form = document.querySelector("#message-form");
const replyOptions = document.querySelector("#reply-options");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const retry = document.querySelector("#retry");
const copy = document.querySelector("#copy");
const copyOutput = document.querySelector("#copy-output");
const copyActualRequest = document.querySelector("#copy-actual-request");
const acknowledgement = document.querySelector("#acknowledgement");
const acknowledgementLabel = document.querySelector("#acknowledgement-label");
const developmentWarning = document.querySelector("#development-warning");
const diagnosticView = document.querySelector("#diagnostics");
const timingSummary = document.querySelector("#timing-summary");
const log = document.querySelector("#conversation-log");
const count = document.querySelector("#message-count");
const statusLine = document.querySelector("#status");
const traceSelect = document.querySelector("#trace-select");
const traceStatus = document.querySelector("#trace-status");
const traceSections = document.querySelector("#trace-sections");
const traceLabels = {
  user_message: "User Message",
  actual_input: "Actual LLM Input",
  raw_output: "Raw LLM Output",
  parsed_proposal: "Parsed Semantic Proposal",
  structural_validation: "Structural Validation",
  task_resolution: "Task Resolution",
  validation: "Validation Report",
  validated_proposal: "Validated Semantic Proposal",
  state_before: "State Before",
  state_after: "State After",
  planner_output: "Final PlannerOutput",
  assistant_response: "Final Assistant Response",
  inference_diagnostics: "Inference Diagnostics",
};
const unavailableTraceReasons = {
  synthetic_capture_not_available: "Requires acknowledged synthetic local Ollama capture.",
  request_privacy_screen: "The request was withheld by privacy screening.",
  privacy_screen: "Withheld by privacy screening.",
  not_reached: "This stage was not reached or has no captured value.",
  not_available: "No result was recorded for this stage.",
  no_assistant_content: "The response contained no assistant text.",
  size_limit: "This section exceeded the capture limit.",
  unsupported_data: "This section could not be stored safely.",
};
let traceRead = 0;
const sections = [...document.querySelectorAll("#context > details")];
const accordions = document.querySelectorAll(".inspector details");

let sessionId;
let plannerInput;
let busy = false;
let pendingRecovery;
let snapshot;
let actualRequest;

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
    failure.turnCommitted = error.turn_committed;
    failure.diagnostics = error.diagnostics;
    throw failure;
  }
  try {
    return await response.json();
  } catch {
    throw new Error("The server returned invalid JSON.");
  }
}

async function showTrace() {
  const revision = ++traceRead;
  const id = traceSelect.value;
  traceSections.replaceChildren();
  if (!id || !sessionId) return;
  traceStatus.textContent = "Loading attempt…";
  try {
    const trace = await request(`/api/sessions/${sessionId}/traces/${id}`, "GET");
    if (revision !== traceRead) return;
    const failure = trace.sections.validation?.value?.failure;
    traceStatus.textContent = failure
      ? `Attempt ${trace.number} · ${trace.status} · ${failure.stage} / ${failure.category}`
      : `Attempt ${trace.number} · ${trace.status}`;
    traceSections.replaceChildren(...Object.entries(traceLabels).map(([key, label]) => {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      const pre = document.createElement("pre");
      summary.textContent = label;
      pre.tabIndex = 0;
      const section = trace.sections[key];
      details.append(summary);
      if (section?.status === "available") {
        const value = typeof section.value === "string" ? section.value : JSON.stringify(section.value, null, 2);
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = `Copy ${label}`;
        button.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(value);
            setStatus(`${label} copied.`);
          } catch {
            setStatus("Clipboard access is unavailable.", true);
          }
        });
        details.append(button);
        pre.textContent = value;
      } else {
        pre.textContent = unavailableTraceReasons[section?.reason] ?? "Unavailable.";
      }
      details.append(pre);
      return details;
    }));
  } catch {
    if (revision === traceRead) traceStatus.textContent = "Unable to load this attempt.";
  }
}

async function refreshTraces() {
  const revision = ++traceRead;
  traceSelect.replaceChildren();
  traceSelect.disabled = true;
  traceSections.replaceChildren();
  traceStatus.textContent = "No attempts recorded.";
  if (!sessionId) return;
  try {
    const traces = await request(`/api/sessions/${sessionId}/traces`, "GET");
    if (revision !== traceRead || !traces.length) return;
    for (const trace of traces) {
      const label = [`#${trace.number}`, trace.status, trace.preview, trace.request_id].filter(Boolean).join(" · ");
      traceSelect.add(new Option(label, trace.request_id));
    }
    traceSelect.selectedIndex = traces.length - 1;
    traceSelect.disabled = false;
    await showTrace();
  } catch {
    if (revision === traceRead) traceStatus.textContent = "Unable to load attempts.";
  }
}

traceSelect.addEventListener("change", showTrace);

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

function renderInputs() {
  const context = snapshot.planner_input;
  const taskCount = context.state.tasks.length;
  const storedHistory = snapshot.full_tools_history;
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
  plannerInput = context;
}

function render(response) {
  validateSession(response);
  if (response.inference) {
    validateSession({ ...response, planner_input: response.inference.pre_inference });
  }
  snapshot = response;
  const options = response.assistant_reply?.input_type === "choice_or_text"
    ? response.assistant_reply.options : [];
  replyOptions.replaceChildren(...options.map(({ label }) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => submitMessage(label));
    return button;
  }));
  replyOptions.hidden = options.length === 0;
  renderInputs();
  const localOllama = response.inspection_acknowledgement_available
    || response.inference?.diagnostics?.provider === "ollama";
  developmentWarning.hidden = localOllama
    || (!response.synthetic_development_mode && !response.acknowledgement_required);
  acknowledgementLabel.hidden = !response.acknowledgement_required;
  acknowledgement.checked = false;
  document.querySelector("#planner-output").textContent = JSON.stringify(response.inference?.output ?? null, null, 2);
  document.querySelector("#compact-proposal").textContent = JSON.stringify(response.inference?.semantic_proposal ?? null, null, 2);
  document.querySelector("#committed-task").textContent = JSON.stringify(response.inference?.committed_task ?? null, null, 2);
  renderDiagnostics(response.inference?.diagnostics);
  renderActualRequest(response.inference?.diagnostics?.actual_ollama_request, "Committed turn");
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
  log.replaceChildren(...messages);
  log.scrollTop = log.scrollHeight;
  count.textContent = `${total} ${total === 1 ? "message" : "messages"}`;
  sessionId = response.session_id;
}

function renderActualRequest(capture, outcome) {
  actualRequest = capture?.body;
  copyActualRequest.disabled = !actualRequest;
  document.querySelector("#actual-request-content").hidden = !actualRequest;
  document.querySelector("#actual-request-status").textContent = capture
    ? `${outcome} · ${capture.request_id}. Synthetic local Ollama request, separate from PlannerInput.`
    : "No request captured. Capture requires acknowledged synthetic local Ollama development and a request that passes privacy screening.";
  const body = actualRequest ? JSON.parse(actualRequest) : {};
  const values = {
    system: body.messages?.[0]?.content ?? "",
    examples: capture?.few_shot || (["p2.1", "p2.2", "p2.3", "p2.4", "p2.5.1"].includes(capture?.prompt_profile)
      ? "Examples are embedded in the profile system prompt." : "None appended."),
    messages: JSON.stringify(body.messages ?? null, null, 2),
    context: body.messages?.[1]?.content ?? "",
    schema: Object.hasOwn(body, "format") ? JSON.stringify(body.format, null, 2) : "No format field sent.",
    options: JSON.stringify({
      prompt_profile: capture?.prompt_profile,
      model: body.model, stream: body.stream, think: body.think, keep_alive: body.keep_alive,
      format: typeof body.format === "object" ? "JSON Schema (shown above)" : body.format,
      options: body.options,
    }, null, 2),
    body: actualRequest ?? "",
  };
  for (const [key, value] of Object.entries(values)) {
    document.querySelector(`#actual-${key}`).textContent = value;
  }
}

function renderDiagnostics(diagnostics) {
  const { attempted_decision: attempt, model_context: modelContext, actual_ollama_request,
    raw_semantic_proposal: raw, semantic_validation: validation, ...metrics } = diagnostics ?? {};
  document.querySelector("#attempted-decision").textContent = JSON.stringify(attempt ?? null, null, 2);
  document.querySelector("#model-context").textContent = JSON.stringify(modelContext ?? null, null, 2);
  document.querySelector("#raw-proposal-inspector").hidden = !raw;
  document.querySelector("#raw-proposal").textContent = JSON.stringify(raw ?? null, null, 2);
  document.querySelector("#semantic-validation-inspector").hidden = !validation;
  document.querySelector("#semantic-validation").textContent = JSON.stringify(validation ?? null, null, 2);
  diagnosticView.textContent = JSON.stringify(diagnostics ? metrics : null, null, 2);
  const total = diagnostics?.timings_ms?.total_backend;
  const count = diagnostics?.external_http_request_count;
  const reasoning = diagnostics?.reasoning_tokens;
  const cache = diagnostics?.provider_metadata_cache?.status;
  const reused = diagnostics?.http_client_reused;
  timingSummary.hidden = total == null && count == null && reasoning == null && cache == null && reused == null;
  timingSummary.textContent = [
    total == null ? "" : `Backend: ${total} ms`,
    count == null ? "" : `External HTTP requests: ${count}`,
    reasoning == null ? "" : `Reasoning tokens: ${reasoning}`,
    cache == null ? "" : `Metadata cache: ${cache}`,
    reused == null ? "" : `HTTP client: ${reused ? "shared" : "new"}`,
  ].filter(Boolean).join(" · ");
}

function setBusy(value) {
  busy = value;
  message.disabled = reset.disabled = acknowledgement.disabled = busy || !sessionId || Boolean(pendingRecovery);
  send.disabled = message.disabled || (snapshot?.acknowledgement_required && !acknowledgement.checked);
  for (const button of replyOptions.children) button.disabled = send.disabled;
  copy.disabled = busy || !sessionId || Boolean(pendingRecovery);
  copyOutput.disabled = copy.disabled || !snapshot?.inference;
  retry.hidden = busy || (Boolean(sessionId) && !pendingRecovery);
  retry.textContent = pendingRecovery ? "Reload Session" : "Retry Connection";
}

async function update(path, pendingText, body) {
  if (busy) return;
  setBusy(true);
  renderDiagnostics(null);
  renderActualRequest(null);
  setStatus(pendingText);
  try {
    render(await request(path, "POST", body));
    message.value = "";
    setStatus("");
  } catch (error) {
    if (error.turnCommitted === false && error.status !== 409) {
      renderDiagnostics(error.diagnostics);
      renderActualRequest(error.diagnostics?.actual_ollama_request, "Failed attempt");
      if (actualRequest) document.querySelector("#actual-request").open = true;
      if (error.diagnostics?.attempted_decision) document.querySelector("#attempt-inspector").open = true;
      if (error.diagnostics) document.querySelector("#inference-diagnostics").open = true;
      setStatus(error.message, true);
    } else if (sessionId && error.status !== 422) {
      pendingRecovery = { requestId: snapshot.planner_input.user_request?.request_id, body };
      setStatus(`${error.message} Reload the session before sending again.`, true);
    } else {
      setStatus(error.message, true);
    }
  } finally {
    setBusy(false);
    void refreshTraces();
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
    const latest = snapshot.planner_input.user_request;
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
    void refreshTraces();
  }
}

function initialize() {
  return update("/api/sessions", "Creating session…");
}

function submitMessage(text) {
  if (!sessionId || send.disabled) return;
  if (!text.trim()) {
    setStatus("Enter a message before sending.", true);
    return;
  }
  update(`/api/sessions/${sessionId}/messages`, "Planner is processing…", {
    message: text, acknowledge_synthetic: acknowledgement.checked,
  });
}
form.addEventListener("submit", (event) => {
  event.preventDefault();
  submitMessage(message.value);
});
acknowledgement.addEventListener("change", () => setBusy(busy));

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
async function copyJson(value, label) {
  try {
    await navigator.clipboard.writeText(JSON.stringify(value, null, 2));
    setStatus(`${label} copied.`);
  } catch {
    setStatus("Clipboard access is unavailable.", true);
  }
}
copy.addEventListener("click", () => copyJson(plannerInput, "Planner JSON"));
copyOutput.addEventListener("click", () => copyJson(snapshot.inference.output, "Planner Output JSON"));
copyActualRequest.addEventListener("click", async () => {
  if (!actualRequest) return;
  try {
    await navigator.clipboard.writeText(actualRequest);
    setStatus("Complete Request JSON copied.");
  } catch {
    setStatus("Clipboard access is unavailable.", true);
  }
});

initialize();
