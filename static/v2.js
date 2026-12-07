"use strict";

const byId = (id) => document.getElementById(id);
const log = byId("v2-log");
const form = byId("v2-form");
const input = byId("v2-message");
const send = byId("v2-send");
const reset = byId("v2-reset");
const statusNode = byId("v2-status");
const discover = byId("v2-readiness");
const feedback = byId("v2-feedback");
const modeButton = byId("v2-mode");
const panelButtons = [...document.querySelectorAll("[data-panel]")];
const failedMessages = new Set();
const failedAttempts = new Map();
const loanInquiryResults = new Map();
const inquiryAnchors = new Map();
const openBalanceDetails = new Set();
const balanceHistory = new Map();
const balanceAnchors = new Map();
const sections = new Map();
let busy = false;
let ready = false;
let session = null;
let attemptedId = null;
let exportAttemptId = null;
let exporting = false;
const exportAttempt = byId("v2-export-attempt");
const exportSession = byId("v2-export-session");
const exportError = byId("v2-export-error");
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
const transportBodies = node("div");
for (const [key, label] of definitions) {
  const details = document.createElement("details");
  const title = document.createElement("summary");
  title.textContent = label;
  const output = document.createElement("pre");
  output.tabIndex = 0;
  if (key === "request" || key === "response") {
    details.className = "raw-body";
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
  if (key === "request" || key === "response") transportBodies.append(details);
}
inspector.append(detail("Raw LLM Input / Output", transportBodies));
addPrimary("state", "Agent State Summary");
const advanced = node("div");
for (const [key, part] of sections) {
  if (key !== "request" && key !== "response") advanced.append(part.details);
}
inspector.append(detail("Advanced Diagnostics", advanced));
const summaries = (key, content) => primary.get(key).replaceChildren(content);

for (const button of panelButtons) {
  button.addEventListener("click", () => {
    const panel = byId(button.dataset.panel);
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", String(!panel.hidden));
  });
}

modeButton.addEventListener("click", () => {
  const developer = modeButton.getAttribute("aria-pressed") !== "true";
  modeButton.setAttribute("aria-pressed", String(developer));
  modeButton.textContent = developer ? "حالت ارائه" : "حالت توسعه‌دهنده";
  document.querySelector(".studio").dataset.mode = developer ? "developer" : "presentation";
  byId("v2-workspace-controls").hidden = !developer;
  for (const button of panelButtons) {
    byId(button.dataset.panel).hidden = !developer || button.getAttribute("aria-expanded") !== "true";
  }
  discover.hidden = !developer && ready;
});

const messages = {
  disabled: "V2 disabled. Set NIUSHA_V2_ENABLED=true and restart to enable it.",
  invalid_model: "NIUSHA_V2_MODEL must be an explicit installed Ollama model tag.",
  V2_INVALID_MODEL: "NIUSHA_V2_MODEL must be an explicit installed Ollama model tag.",
  invalid_base_url: "NIUSHA_V2_BASE_URL must be a loopback or approved internal Ollama origin.",
  invalid_lan_configuration: "V2 LAN access requires a valid enable flag, CIDR list, and host list.",
  invalid_input_profile: "NIUSHA_V2_INPUT_PROFILE must be full, no_history, or compact.",
  invalid_max_tokens: "NIUSHA_V2_MAX_TOKENS must be a decimal integer from 1 to 2147483647.",
  V2_INVALID_MAX_TOKENS: "NIUSHA_V2_MAX_TOKENS must be a decimal integer from 1 to 2147483647.",
  invalid_num_ctx: "NIUSHA_V2_NUM_CTX must be a positive decimal integer greater than NIUSHA_V2_MAX_TOKENS.",
  V2_INVALID_NUM_CTX: "NIUSHA_V2_NUM_CTX must be a positive decimal integer greater than NIUSHA_V2_MAX_TOKENS.",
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
  DESTINATION_TASK_AMBIGUOUS: "More than one transfer is waiting for a destination identifier.",
  V2_SESSION_UNAVAILABLE: "The V2 session is unavailable. Reload to start a session.",
  OUTCOME_UNAVAILABLE: "The banking outcome is still unavailable.",
  RECONCILIATION_REQUIRED: "Reconcile the unresolved financial operation before resetting.",
};

const publicErrors = {
  STALE_INTERACTION: "این گزینه دیگر معتبر نیست. از گزینه‌های فعلی استفاده کنید.",
  FINANCIAL_CHOICE_REQUIRED: "برای ادامه از گزینه‌های عملیات یا بررسی نتیجه استفاده کنید.",
  SENSITIVE_INPUT: "لطفاً اطلاعات محرمانه وارد نکنید.",
  DESTINATION_TASK_AMBIGUOUS: "برای چند انتقال شماره مقصد لازم است. ابتدا یکی از درخواست‌ها را لغو کنید.",
  V2_NOT_READY: "مدل برای دریافت پیام آماده نیست. آمادگی مدل را بررسی کنید.",
  V2_SESSION_UNAVAILABLE: "نشست در دسترس نیست. صفحه را دوباره بار کنید.",
  RECONCILIATION_REQUIRED: "پیش از شروع گفت‌وگوی جدید، نتیجهٔ عملیات نامشخص را بررسی کنید.",
  OUTCOME_UNAVAILABLE: "نتیجهٔ عملیات هنوز در دسترس نیست.",
};

async function api(path, options = {}) {
  const response = await fetch("/api/v2/" + path, { cache: "no-store", ...options });
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(messages[body.detail] || (typeof body.detail === "string" ? body.detail : "Request failed."));
    error.code = body.detail;
    error.publicMessage = publicErrors[body.detail];
    throw error;
  }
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

const persianNumber = new Intl.NumberFormat("fa-IR");
const bankingId = /\bSYN-(?:RECIPIENT|ACCOUNT|CARD|LOAN|INSTALLMENT)-[A-Z0-9-]+\b/g;
const confirmationPhrase = /تأیید عملیات [a-p]{32}\b/g;
const taskPrefix = /^کار ([a-f0-9]{32}) · /gm;

function visibleText(text) {
  return text.replace(/\s*\((SYN-(?:RECIPIENT|ACCOUNT|CARD|LOAN|INSTALLMENT)-[A-Z0-9-]+)\)/g, "")
    .replace(bankingId, "مرجع ثبت‌شده").replace(confirmationPhrase, "تأیید عملیات");
}

function confirmationControl(actions, task) {
  const action = actions[0];
  const card = node("div", null, "confirmation-card");
  const binding = task?.confirmation;
  const operation = binding?.prepared_operation;
  if (binding?.assistant_message_id === action.assistant_message_id && binding.task_revision === action.task_revision
      && Number.isSafeInteger(operation?.arguments?.amount_rial) && Number.isSafeInteger(operation.fee_rial)) {
    const values = node("dl", null, "summary-values");
    for (const [label, value] of [["مبلغ", operation.arguments.amount_rial], ["کارمزد", operation.fee_rial]]) {
      const item = node("div");
      item.append(node("dt", label), node("dd", persianNumber.format(value) + " ریال"));
      values.append(item);
    }
    card.append(values);
  }
  const confirm = actions.find((item) => item.field === "confirm");
  card.append(node("p", confirm ? "عملیات را تأیید، ویرایش یا لغو کنید." : "مهلت تأیید پایان یافته است."));
  for (const [field, label] of [["confirm", "تأیید عملیات"], ["cancel", "لغو عملیات"], ["edit", "ویرایش عملیات"]]) {
    const choice = actions.find((item) => item.field === field);
    if (field === "edit" && (!choice || financialChoicePending())) continue;
    const button = node("button", label, field === "confirm" ? "primary" : undefined);
    button.type = "button";
    if (choice) {
      button.dataset.turnAction = "true";
      button.addEventListener("click", () => submit(choice.text, choice.action));
    } else {
      button.disabled = true;
    }
    card.append(button);
  }
  return card;
}

function renderWelcome() {
  const welcome = node("div", null, "conversation-empty");
  welcome.append(node("h3", "چطور می‌توانم کمک کنم؟"),
    node("p", "برای موجودی حساب، پرداخت قسط یا انتقال وجه چه کمکی از دستم برمی‌آید؟"));
  log.append(welcome);
}

function balanceDisclosure(result, key) {
  const disclosure = node("details", null, "balance-disclosure");
  disclosure.open = openBalanceDetails.has(key);
  disclosure.append(node("summary", "جزئیات موجودی " + ({account: "حساب‌ها", card: "کارت‌ها", combined: "حساب‌ها و کارت‌ها"}[result.scope] || "منابع")));
  const list = node("dl", null, "balance-rows");
  for (const item of result.items) {
    const line = node("div", null, "balance-row");
    line.append(node("dt", item.label), node("dd", persianNumber.format(item.balance_rial) + " ریال"));
    list.append(line);
  }
  disclosure.append(list);
  disclosure.addEventListener("toggle", () => {
    if (!disclosure.isConnected) return;
    if (disclosure.open) openBalanceDetails.add(key);
    else openBalanceDetails.delete(key);
  });
  return disclosure;
}

function validBalance(result) {
  return result?.kind === "balance" && ["TOTAL", "LIST"].includes(result.query_type)
    && Array.isArray(result.items) && result.items.length > 0
    && result.items.every((item) => typeof item?.label === "string" && Number.isSafeInteger(item.balance_rial));
}

function renderBalanceDetails(record) {
  const anchor = balanceAnchors.get(record.message_id);
  if (!anchor) return;
  const projected = Array.isArray(record.balance_inquiries) ? record.balance_inquiries.filter(validBalance) : [];
  const results = projected.length ? projected : (balanceHistory.get(record.request_id) || []);
  anchor.replaceChildren(...results.map((result, index) => balanceDisclosure(result, record.message_id + ":" + index)));
}

function recoverBalanceHistory(records) {
  if (!Array.isArray(records)) return;
  const committed = new Set(session.chat.filter((record) => record.role === "assistant").map((record) => record.request_id));
  const next = new Map();
  for (const record of records) {
    if (record.session_id !== session.session_id || !committed.has(record.request_id)
        || record.call_status !== "PROCESSED" || record.result?.status !== "COMPLETED") continue;
    const result = record.result.data;
    const balance = validBalance(result) ? result : result?.balance;
    if (!validBalance(balance)) continue;
    if (!next.has(record.request_id)) next.set(record.request_id, []);
    next.get(record.request_id).push(balance);
  }
  balanceHistory.clear();
  for (const [key, values] of next) balanceHistory.set(key, values);
  for (const record of session.chat) {
    if (record.role === "assistant" && !(Array.isArray(record.balance_inquiries)
        && record.balance_inquiries.some(validBalance))) renderBalanceDetails(record);
  }
}

function renderState() {
  if (!session) return;
  data("current", session.state);
  const actions = new Map();
  for (const action of session.actions) {
    const messageId = action.display_message_id ?? action.assistant_message_id;
    if (!actions.has(messageId)) actions.set(messageId, []);
    actions.get(messageId).push(action);
  }
  const tasks = new Map(session.state.tasks.map((task) => [task.task_id, task]));
  inquiryAnchors.clear();
  balanceAnchors.clear();
  log.replaceChildren();
  const committedRequests = new Set(session.chat.map((record) => record.request_id));
  for (const requestId of committedRequests) failedAttempts.delete(requestId);
  const committedIds = new Set(session.chat.map((record) => record.message_id));
  const appendFailures = (anchor) => {
    for (const attempt of failedAttempts.values()) {
      const after = committedIds.has(attempt.after) ? attempt.after : null;
      if (after !== anchor) continue;
      const user = node("article", null, "message");
      user.dataset.role = "user";
      user.append(node("p", visibleText(attempt.message), "message-text"));
      const assistant = node("article", null, "message message-error");
      assistant.dataset.role = "assistant";
      assistant.append(node("p", attempt.error, "message-text"));
      log.append(user, assistant);
    }
  };
  appendFailures(null);
  for (const record of session.chat) {
    const row = document.createElement("article");
    row.className = "message"; row.dataset.role = record.role;
    if (failedMessages.has(record.message_id)) row.classList.add("message-error");
    const rowActions = actions.get(record.message_id) || [];
    const groups = new Map();
    const taskNumbers = new Map();
    const content = record.role === "assistant" ? record.content.replace(taskPrefix, (_, taskId) => {
      if (!taskNumbers.has(taskId)) taskNumbers.set(taskId, taskNumbers.size + 1);
      return "درخواست " + persianNumber.format(taskNumbers.get(taskId)) + " · ";
    }) : record.content;
    const text = node("p", visibleText(content), "message-text");
    text.dir = "auto";
    row.append(text);
    if (record.role === "assistant") {
      const anchor = node("div", null, "inquiry-details");
      row.append(anchor);
      inquiryAnchors.set(record.message_id, anchor);
      renderLoanInquiryDetails(record.message_id);
      const balanceAnchor = node("div", null, "balance-details");
      row.append(balanceAnchor);
      balanceAnchors.set(record.message_id, balanceAnchor);
      renderBalanceDetails(record);
      if (Array.isArray(record.banking_details)) {
        for (const result of record.banking_details) {
          row.append(studioViews.bankingDetailsRows(result));
        }
      }
      if (Array.isArray(record.transaction_inquiries)) {
        for (const result of record.transaction_inquiries) {
          row.append(studioViews.transactionInquiryRows(result, true));
        }
      }
    }
    for (const action of rowActions) {
      if (!groups.has(action.task_id)) groups.set(action.task_id, []);
      if (!taskNumbers.has(action.task_id)) taskNumbers.set(action.task_id, taskNumbers.size + 1);
      groups.get(action.task_id).push(action);
    }
    for (const [taskId, options] of groups) {
      const group = node("div", null, "message-options");
      if (taskNumbers.size > 1) group.append(node("p", "درخواست " + persianNumber.format(taskNumbers.get(taskId)), "option-group-label"));
      const operationActions = options.filter((action) => ["confirm", "cancel", "edit"].includes(action.field));
      if (operationActions.length) {
        group.append(confirmationControl(operationActions, tasks.get(taskId)));
        row.append(group);
        continue;
      }
      if (financialChoicePending()) continue;
      const choices = node("div", null, "actions option-buttons");
      const labels = options.map((action) => visibleText(action.text));
      const occurrences = new Map();
      for (const [index, action] of options.entries()) {
        const label = labels[index];
        const count = (occurrences.get(label) ?? 0) + 1;
        occurrences.set(label, count);
        const duplicate = labels.filter((value) => value === label).length > 1;
        const button = node("button", duplicate ? label + " · گزینهٔ " + persianNumber.format(count) : label);
        button.type = "button";
        button.dataset.turnAction = "true";
        button.addEventListener("click", () => submit(action.text, action.action));
        choices.append(button);
      }
      if (choices.childElementCount) group.append(choices);
      row.append(group);
    }
    log.append(row);
    appendFailures(record.message_id);
  }
  if (!session.chat.length && !failedAttempts.size) renderWelcome();
  const unresolved = session.state.tasks.filter((task) => ["EXECUTING", "RECONCILIATION_REQUIRED"].includes(task.status));
  for (const [index, task] of unresolved.entries()) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.turnAction = "true";
    const operation = task.prepared_operation?.arguments;
    const amount = Number.isSafeInteger(operation?.amount_rial) ? " · " + persianNumber.format(operation.amount_rial) + " ریال" : "";
    const number = unresolved.length > 1 ? " · درخواست " + persianNumber.format(index + 1) : "";
    button.textContent = "بررسی نتیجهٔ نامشخص" + number + amount;
    button.addEventListener("click", () => perform(async () => {
      try {
        session = await post("reconcile", { task_id: task.task_id });
        renderState();
      } finally {
        await renderInspection();
      }
      await refreshBank();
      const outcome = session.outcome;
      const confirmedResult = {
        SUCCEEDED: "رسید عملیات ثبت شد."
          + (outcome.transaction_id ? " شماره پیگیری: " + outcome.transaction_id : ""),
        FAILED: "نتیجهٔ ثبت‌شده: عملیات انجام نشد.",
        PENDING: "نتیجهٔ عملیات هنوز مشخص نیست.",
        UNKNOWN: "نتیجهٔ عملیات هنوز مشخص نیست.",
      };
      showFeedback(confirmedResult[outcome.status] ?? "نتیجهٔ عملیات در دسترس نیست.");
      return "Banking outcome: " + outcome.status;
    }, "Checking banking outcome…", "در حال بررسی نتیجهٔ عملیات…"));
    log.append(button);
  }
  updateControls();
  log.scrollTop = log.scrollHeight;
}

function renderLoanInquiryDetails(messageId) {
  const anchor = inquiryAnchors.get(messageId);
  if (!anchor) return;
  const cards = [];
  for (const result of loanInquiryResults.get(messageId) ?? []) {
    const rows = studioViews.loanInquiryRows(result, true);
    if (rows.childElementCount) cards.push(detail("جزئیات استعلام", rows));
  }
  anchor.replaceChildren(...cards);
}

function renderReadiness(readiness) {
  const badge = byId("v2-capability");
  badge.textContent = (readiness.status || "unavailable").replaceAll("_", " ");
  badge.dataset.tone = readiness.status === "advertised_ready" ? "good" : "";
  badge.title = messages[readiness.status] ?? badge.textContent;
  discover.hidden = modeButton.getAttribute("aria-pressed") !== "true" && readiness.status === "advertised_ready";
}

function renderPrimary(trace, transport) {
  summaries("overview", studioViews.overview(trace));
  summaries("calls", studioViews.calls(trace));
  summaries("inputs", studioViews.inputs(trace?.stages.logical_context, trace?.stages.recent_reference_origins));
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
      || snapshot.transactions.some((record) => typeof record.operation?.arguments?.tool !== "string"
        && !(typeof record.description === "string" && Array.isArray(record.postings)))) {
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
  recoverBalanceHistory(inspection.stored_tools_history);
  const trace = inspection.trace;
  const messageId = trace?.response?.assistant_message_id;
  if (messageId && inquiryAnchors.has(messageId)) {
    const results = (trace.tool_records ?? [])
      .filter((record) => record.result?.status === "COMPLETED")
      .map((record) => studioViews.loanInquiryData(record.result.data)).filter(Boolean);
    if (results.length && !loanInquiryResults.has(messageId)) {
      loanInquiryResults.set(messageId, results);
      renderLoanInquiryDetails(messageId);
    }
  }
  attemptedId = requestId || trace?.request_id || null;
  exportAttemptId = trace?.request_id ?? null;
  updateControls();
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

function financialChoicePending() {
  return session?.state.tasks.some((task) =>
    ["EXECUTING", "RECONCILIATION_REQUIRED"].includes(task.status));
}

function updateControls() {
  input.disabled = busy || !ready || !session || financialChoicePending();
  send.disabled = input.disabled;
  reset.disabled = busy || !session;
  discover.disabled = busy;
  bankRefresh.disabled = !session || bankLoad !== null;
  exportAttempt.disabled = exporting || busy || !session || !exportAttemptId || configuration?.diagnostic_export === false;
  exportSession.disabled = exporting || busy || !session || configuration?.diagnostic_export === false;
  for (const button of log.querySelectorAll("[data-turn-action]")) button.disabled = busy || !ready;
}

async function downloadDiagnostics(attemptId = null) {
  if (!session || exporting || busy) return;
  const sessionId = session.session_id;
  exporting = true;
  exportError.hidden = true;
  updateControls();
  try {
    const endpoint = attemptId ? "diagnostic-export?request_id=" + encodeURIComponent(attemptId) : "diagnostic-export";
    const report = await api(endpoint);
    if (report.session_id !== sessionId || session?.session_id !== sessionId ||
        (attemptId && report.attempt?.attempt_id !== attemptId)) {
      throw new Error("The selected diagnostics are no longer available.");
    }
    const basename = attemptId ? "attempt-" + attemptId : "session-" + sessionId;
    const file = new Blob([JSON.stringify(report, null, 2) + "\n"], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(file);
    const link = node("a");
    link.href = url;
    link.download = "niusha-" + basename + ".json";
    document.body.append(link);
    try { link.click(); }
    finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  } catch (error) {
    exportError.textContent = "JSON download failed. " + error.message;
    exportError.hidden = false;
  } finally {
    exporting = false;
    updateControls();
  }
}

exportAttempt.addEventListener("click", () => {
  if (exportAttemptId) void downloadDiagnostics(exportAttemptId);
});
exportSession.addEventListener("click", () => void downloadDiagnostics());

function showFeedback(message, tone = "") {
  feedback.textContent = message;
  feedback.dataset.tone = tone;
  feedback.hidden = !message;
}

async function perform(operation, loading = "Loading…", conversationLoading = "") {
  if (busy) return;
  busy = true;
  updateControls();
  statusNode.textContent = loading;
  statusNode.classList.remove("error-text");
  if (conversationLoading) showFeedback(conversationLoading, "loading");
  try {
    statusNode.textContent = await operation();
    if (conversationLoading && feedback.dataset.tone === "loading") showFeedback("");
  } catch (error) {
    statusNode.textContent = error.message;
    statusNode.classList.add("error-text");
    if (conversationLoading) {
      showFeedback(error.publicMessage ?? "درخواست پردازش نشد. لطفاً وضعیت را بررسی کنید.", "error");
    }
  }
  finally { busy = false; updateControls(); }
}

async function submit(message, action) {
  if (!message.trim() || !ready || (!action && financialChoicePending())) return;
  const identifierText = message.trim().replace(/[ \t-]/g, "").toUpperCase();
  const identifierEntry = !action && session.state.tasks.some((task) =>
    task.status === "COLLECTING_INFORMATION" && task.data.destination_collection?.status === "IDENTIFIER"
  ) && /^(?:IR)?[0-9۰-۹٠-٩]+$/.test(identifierText);
  const iban = identifierText.startsWith("IR");
  const digits = iban ? identifierText.slice(2) : identifierText;
  const failureMessage = identifierEntry
    ? "شماره مقصد: " + (iban ? "IR " : "") + "••••" + (digits.length > 4 ? " " + digits.slice(-4) : "")
    : message;
  return perform(async () => {
    // Plain HTTP on an internal IP can use getRandomValues but not randomUUID.
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    const requestId = [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
    const request = { request_id: requestId, message, ...(action ? { action } : {}) };
    exportAttemptId = null;
    const after = session.chat.at(-1)?.message_id ?? null;
    for (const key of ["request", "response"]) raw(key);
    for (const key of ["context", "intelligence", "validation", "tools", "stored_tools", "before", "after", "confirmation", "final", "metadata"]) data(key, null);
    renderPrimary(null);
    byId("v2-correlation").textContent = "Attempt " + request.request_id;
    try {
      session = await post("messages", request);
    } catch (error) {
      if (["STALE_INTERACTION", "FINANCIAL_CHOICE_REQUIRED"].includes(error.code)) {
        const current = await api("session").catch(() => null);
        if (current) setSession(current);
      }
      const [inspection] = await Promise.allSettled([renderInspection(request.request_id), refreshBank()]);
      failedAttempts.set(request.request_id, { after, message: failureMessage,
        error: error.publicMessage ?? "درخواست پردازش نشد. لطفاً وضعیت را بررسی کنید." });
      renderState();
      if (inspection.status === "rejected") {
        throw Object.assign(new Error(error.message + " · Inspector: " + inspection.reason.message),
          { publicMessage: error.publicMessage });
      }
      throw error;
    }
    if (!action) input.value = "";
    if (session.response.error) {
      if (session.response.assistant_message_id) failedMessages.add(session.response.assistant_message_id);
      else failedAttempts.set(request.request_id, { after, message: failureMessage, error: session.response.error.message });
    }
    renderState();
    const [inspection] = await Promise.allSettled([renderInspection(request.request_id), refreshBank()]);
    const result = session.response.error?.message ?? "Ready";
    if (session.response.error) statusNode.classList.add("error-text");
    return inspection.status === "rejected" ? result + " · Inspector: " + inspection.reason.message : result;
  }, "Inference in progress…", "در حال بررسی درخواست شما…");
}

let composingMessage = false;
input.addEventListener("compositionstart", () => { composingMessage = true; });
input.addEventListener("compositionend", () => { composingMessage = false; });
input.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || composingMessage || event.keyCode === 229) return;
  event.preventDefault();
  if (!event.repeat && !send.disabled && input.value.trim()) form.requestSubmit(send);
});
form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!composingMessage && !send.disabled) submit(input.value);
});
reset.addEventListener("click", () => perform(async () => {
  setSession(await post("reset"));
  input.value = "";
  failedMessages.clear();
  failedAttempts.clear();
  exportAttemptId = null;
  exportError.hidden = true;
  loanInquiryResults.clear();
  openBalanceDetails.clear();
  balanceHistory.clear();
  balanceAnchors.clear();
  renderState();
  await Promise.all([renderInspection(), refreshBank()]);
  return "Conversation reset. Synthetic banking data retained.";
}, "Resetting conversation…", "در حال شروع گفت‌وگوی جدید…"));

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
}, "Checking advertised capability…", "در حال بررسی آمادگی مدل…"));

renderWelcome();
perform(async () => {
  let state;
  try {
    state = await api("readiness");
    renderReadiness(state);
    if (["disabled", "invalid_model", "invalid_base_url", "invalid_input_profile", "invalid_max_tokens", "invalid_num_ctx",
      "invalid_lan_configuration", "persian_text_unavailable"]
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
  byId("v2-provider").textContent = configuration.provider;
  byId("v2-model").hidden = false;
  byId("v2-provider").hidden = false;
  data("config", configuration);
  await renderInspection();
}

bankRefresh.addEventListener("click", () => {
  if (session && !bankLoad) void refreshBank();
});
renderPrimary(null);

