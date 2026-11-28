"use strict";

const $ = id => document.getElementById(id);
const faNumber = new Intl.NumberFormat("fa-IR");
const faDate = new Intl.DateTimeFormat("fa-IR", {dateStyle: "medium", timeStyle: "short"});
const faTime = new Intl.DateTimeFormat("fa-IR", {hour: "numeric", minute: "2-digit"});
const pages = {overview: "نمای کلی", chat: "چت با نیوشا", transactions: "تراکنش‌ها", cards: "کارت‌های بانکی", sms: "صندوق پیامک آزمایشی"};
const transactionTypes = {CARD_TO_CARD: "کارت‌به‌کارت", ACCOUNT_TO_ACCOUNT: "حساب‌به‌حساب"};
const statuses = {
  SUCCEEDED: ["انجام‌شده", "good"], FAILED: ["ناموفق", "bad"], REJECTED: ["ردشده", "bad"],
  CANCELLED: ["لغوشده", ""], PENDING: ["در انتظار", "wait"]
};
const state = {
  page: "overview", overviewLoad: 0, overviewCards: [], fixture: "demo", threads: [], thread: null, transactions: null, cards: null,
  card: null, recipients: [], recipientLoad: 0, sms: [], selectedSms: null, request: {transactions: 0, cards: 0, card: 0}, sending: false
};

function element(tag, classes, text) {
  const el = document.createElement(tag);
  if (classes) el.className = classes;
  if (text !== undefined) el.textContent = text;
  return el;
}
function icon(name, classes) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  if (classes) svg.setAttribute("class", classes);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}
function money(irr) {
  const value = typeof irr === "bigint" ? irr : Number.isSafeInteger(irr) ? BigInt(irr) : null;
  if (value === null) return "—";
  return value % 10n === 0n ? faNumber.format(value / 10n) + " تومان" : faNumber.format(value) + " ریال";
}
function mask(value) {
  const suffix = value?.match(/([0-9]{4})$/)?.[1];
  return suffix ? "•••• " + suffix.replace(/[0-9]/g, digit => "۰۱۲۳۴۵۶۷۸۹"[digit]) : "—";
}
function labelStatus(code) {
  return statuses[code]?.[0] || "نامشخص";
}
function badge(code) {
  return element("span", "badge " + (statuses[code]?.[1] || ""), labelStatus(code));
}
function empty(target, name, text) {
  const body = element("div", "empty");
  body.append(icon(name), element("p", "", text));
  target.replaceChildren(body);
}
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, 3400);
}
async function request(path, options = {}) {
  const headers = options.body ? {"Content-Type": "application/json"} : {};
  if (options.session?.token) headers.Authorization = "Bearer " + options.session.token;
  const response = await fetch(path, {method: options.body ? "POST" : "GET", headers,
    body: options.body ? JSON.stringify(options.body) : undefined, cache: "no-store"});
  if (!response.ok) throw Object.assign(new Error("request"), {status: response.status});
  return response.json();
}
async function session(thread) {
  if (!thread.session) {
    thread.session = request("/api/v1/sessions", {body: {fixture: thread.fixture}}).catch(error => {
      thread.session = null;
      throw error;
    });
  }
  return thread.session;
}
async function banking(view, thread, card) {
  const active = await session(thread);
  const params = new URLSearchParams({session_id: active.session_id});
  if (card) params.set("card", card);
  try {
    return await request("/api/v1/banking/" + view + "?" + params, {session: active});
  } catch (error) {
    if (error.status === 401) {
      thread.session = null;
      thread.version = 0;
    }
    throw error;
  }
}
function newConversation() {
  const thread = {id: crypto.randomUUID(), fixture: state.fixture, session: null, version: 0,
    messages: [{style: "assistant", text: "سلام! من نیوشا هستم. می‌تونم موجودی کارت یا آخرین تراکنشت رو بررسی کنم.", at: new Date()}],
    diagnostics: null};
  state.threads.unshift(thread);
  state.threads = state.threads.slice(0, 8);
  state.thread = thread;
  renderChat();
}
function chatBubble(message, current) {
  if (current && message.style === "clarification") {
    const first = message.text.search(/(?:^|[\s،])([0-9۰-۹]{1,2})\.\s/);
    const choices = [...message.text.matchAll(/(?:^|[\s،])([0-9۰-۹]{1,2})\.\s*([^\n،]+)/g)];
    if (first >= 0 && choices.length > 1 && choices.every(choice => /[•]{4}\s*[0-9۰-۹]{4}/.test(choice[2]))) {
      const bubble = element("div", "bubble");
      bubble.append(element("p", "", message.text.slice(0, first).trim()));
      const list = element("div", "chat-options");
      choices.forEach((choice, index) => {
        const button = element("button", "button outline", choice[2].trim());
        button.type = "button";
        button.onclick = () => {
          if (state.sending) return;
          // Submit the same ordinal the user could type into the existing chat.
          if (searchable(choice[1]) !== String(index + 1)) return;
          $("message").value = choice[1];
          $("chat").requestSubmit();
        };
        list.append(button);
      });
      bubble.append(list);
      return bubble;
    }
  }
  if (message.style === "system" && message.pending) {
    const status = element("p", "bubble typing");
    status.append(element("span", "typing-dots"), element("span", "", message.text));
    return status;
  }
  if (message.style !== "confirmation") return element("p", "bubble", message.text);
  const lines = message.text.split("\n");
  const labels = ["مبلغ", "مبدأ", "مقصد", "گیرنده"];
  if (!labels.every((label, i) => lines[i]?.startsWith(label + ": ")) ||
      lines.length < 5 || lines.slice(0, 4).some(line => !line.split(": ")[1]?.trim())) {
    return element("p", "bubble", message.text);
  }
  const summary = element("div", "bubble confirmation-summary");
  const details = element("dl", "confirmation-fields");
  labels.forEach((label, i) => {
    const row = element("div");
    row.append(element("dt", "", label), element("dd", "", lines[i].slice(label.length + 2)));
    details.append(row);
  });
  summary.append(element("strong", "", "بررسی انتقال"), details,
    element("p", "confirmation-prompt", lines.slice(4).join("\n")));
  return summary;
}

function renderChat() {
  const messages = $("messages");
  messages.replaceChildren();
  for (const msg of state.thread.messages) {
    const row = element("div", "message-row " + msg.style);
    if (!["user", "system"].includes(msg.style)) {
      const face = element("span", "message-face");
      face.append(icon("brand"));
      row.append(face);
    }
    const content = element("div", "message-content");
    content.append(chatBubble(msg, msg === state.thread.messages.at(-1)), element("time", "message-time", faTime.format(msg.at)));
    row.append(content);
    messages.append(row);
  }
  messages.scrollTop = messages.scrollHeight;
  const visibleThreads = state.threads.filter(t => t.messages.some(m => m.style === "user"));
  $("previous").hidden = visibleThreads.length < 1;
  $("conversations").replaceChildren(...visibleThreads.map(thread => {
    const option = element("button", "", thread.messages.find(msg => msg.style === "user").text);
    option.type = "button";
    option.setAttribute("aria-current", String(thread === state.thread));
    option.onclick = () => {
      if (state.sending) return;
      state.thread = thread;
      $("chat-error").hidden = true;
      renderChat();
    };
    return option;
  }));
  $("diagnostics").hidden = !state.thread.diagnostics;
  renderInspection(state.thread.diagnostics);
}
function appendChat(thread, style, text, pending = false) {
  thread.messages.push({style, text, pending, at: new Date()});
  if (thread === state.thread) renderChat();
}
$("chat").addEventListener("submit", async event => {
  event.preventDefault();
  const text = $("message").value.trim(), thread = state.thread;
  if (!text || state.sending) return;
  state.sending = $("send").disabled = $("new-chat").disabled = true;
  $("chat-error").hidden = true;
  $("message").value = "";
  const display = text.replace(/[0-9۰-۹٠-٩](?:[\s\u200c\u2010-\u2015-]*[0-9۰-۹٠-٩]){11,}/g, value =>
    "•••• " + value.match(/[0-9۰-۹٠-٩]/g).slice(-4).join(""));
  appendChat(thread, "user", display);
  appendChat(thread, "system", "در حال بررسی درخواست…", true);
  try {
    const active = await session(thread);
    const reply = await request("/api/v1/chat", {session: active, body: {request_id: crypto.randomUUID(),
      session_id: active.session_id, expected_state_version: thread.version, message: text}});
    thread.version = reply.state_version;
    if (reply.sms_event?.type === "MOCK_OTP_DELIVERED") {
      receiveDemoSms({sender: "پیامک انتقال آزمایشی نیوشا", received: new Date(),
        code: Number(reply.sms_event.code), event: reply.sms_event, thread});
    }
    thread.diagnostics = reply.diagnostics || null;
    thread.messages.pop();
    const kind = reply.response_type === "CONFIRMATION_REQUIRED" ? "confirmation"
      : ["CLARIFICATION_REQUIRED", "OTP_REQUIRED", "OFFER"].includes(reply.response_type) ? "clarification"
      : ["RESULT", "PARTIAL_RESULT"].includes(reply.response_type) ? "operation" : "assistant";
    appendChat(thread, kind, reply.message);
  } catch (error) {
    thread.messages.pop();
    if (error.status === 401 || error.status === 409) {
      thread.session = null; thread.version = 0;
      appendChat(thread, "system", "نشست گفت‌وگو تازه شد. لطفاً درخواست را دوباره بفرستید.");
    } else {
      renderChat();
    }
    if (thread === state.thread) {
      $("chat-error").textContent = "دریافت پاسخ ممکن نشد. دوباره تلاش کنید.";
      $("chat-error").hidden = false;
      $("message").value = text;
    }
  } finally {
    state.sending = $("send").disabled = $("new-chat").disabled = false;
    if (state.page === "chat") $("message").focus();
  }
});
document.querySelectorAll("[data-prompt]").forEach(button => button.addEventListener("click", () => {
  $("message").value = button.dataset.prompt;
  $("message").focus();
}));
$("new-chat").onclick = () => {
  $("message").value = "";
  $("chat-error").hidden = true;
  newConversation();
  $("message").focus();
};

function fields(items) {
  const list = element("dl", "fields");
  for (const [label, value] of items) {
    const field = element("div", "field");
    field.append(element("dt", "", label), element("dd", "", value));
    list.append(field);
  }
  return list;
}
function modal(title, content) {
  $("dialog-title").textContent = title;
  $("dialog-content").replaceChildren(content);
  if (!$("details-dialog").open) $("details-dialog").showModal();
}
function transactionDetail(tx) {
  const items = [
    ["نوع تراکنش", transactionTypes[tx.transaction_type] || "تراکنش بانکی"],
    ["جهت", "خروجی"], ["وضعیت", labelStatus(tx.status)], ["مبلغ", money(tx.amount_irr)],
    ["تاریخ و ساعت", faDate.format(new Date(tx.timestamp))], ["مبدأ (پوشانده‌شده)", mask(tx.masked_resource)]
  ];
  if (tx.reference) items.push(["شمارهٔ پیگیری", tx.reference]);
  modal("جزئیات تراکنش", fields(items));
}
function summary(transactions) {
  const settled = transactions.filter(tx => tx.status === "SUCCEEDED");
  const totalOutgoing = settled.every(tx => Number.isSafeInteger(tx.amount_irr))
    ? settled.reduce((sum, tx) => sum + BigInt(tx.amount_irr), 0n) : null;
  const values = [
    ["history", "blue", "تراکنش‌های دریافتی از سرویس", faNumber.format(transactions.length), "در بازهٔ سوابق اخیر"],
    ["wallet", "mint", "مبلغ ورودی", "—", "دادهٔ ورودی در این نما موجود نیست"],
    ["card", "purple", "مبلغ خروجی", money(totalOutgoing), "مجموع تراکنش‌های انجام‌شده در این فهرست"],
    ["clock", "blue", "آخرین وضعیت", transactions[0] ? labelStatus(transactions[0].status) : "—", "آخرین تراکنش ثبت‌شده"]
  ];
  $("transaction-summary").replaceChildren(...values.map(([glyph, color, title, value, note]) => {
    const item = element("article", "panel summary-card"), graphic = element("span", "summary-icon " + color);
    graphic.append(icon(glyph));
    item.append(graphic, element("p", "", title), element("strong", "", value), element("small", "", note));
    return item;
  }));
}
function searchable(value) {
  return String(value).replace(/[۰-۹٠-٩]/g, char => String(char.charCodeAt(0) & 15))
    .replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/[٬,]/g, "").trim().toLowerCase();
}
function renderTransactions() {
  if (!state.transactions) return;
  const type = $("transaction-type").value, status = $("transaction-status").value;
  const search = searchable($("transaction-search").value), days = Number($("transaction-date").value);
  const after = Date.now() - days * 86400000;
  const filtered = state.transactions.filter(tx => {
    const keyword = searchable([transactionTypes[tx.transaction_type], labelStatus(tx.status),
      tx.masked_resource, tx.amount_irr, money(tx.amount_irr), tx.reference, faDate.format(new Date(tx.timestamp))].join(" "));
    return (!type || tx.transaction_type === type) && (!status || tx.status === status) &&
      (!days || +new Date(tx.timestamp) >= after) && (!search || keyword.includes(search));
  });
  $("transaction-count").textContent = faNumber.format(filtered.length) + " مورد";
  $("transaction-state").textContent = filtered.length ? "" :
    state.transactions.length ? "تراکنشی مطابق این فیلترها پیدا نشد." : "تراکنش اخیری ثبت نشده است.";
  $("transaction-table").hidden = !filtered.length;
  $("transaction-rows").replaceChildren(...filtered.map(tx => {
    const row = element("tr"), title = element("td"), name = element("div", "transaction-name");
    const typeIcon = element("span", "suggestion-icon blue"), copy = element("span");
    typeIcon.append(icon("history"));
    copy.append(element("strong", "", transactionTypes[tx.transaction_type] || "تراکنش بانکی"),
      element("small", "", "خروجی · " + mask(tx.masked_resource)));
    if (tx.reference) {
      const reference = element("small", "transaction-reference", "پیگیری · " + tx.reference.slice(-8));
      copy.append(reference);
    }
    name.append(typeIcon, copy); title.append(name);
    const amount = element("td", "transaction-amount", money(tx.amount_irr));
    const date = element("td", "transaction-date", faDate.format(new Date(tx.timestamp)));
    const statusCell = element("td", "transaction-status"); statusCell.append(badge(tx.status));
    const details = element("td", "transaction-details"), open = element("button", "icon-button detail-button");
    open.type = "button"; open.setAttribute("aria-label", "جزئیات تراکنش");
    open.append(icon("chevron")); open.onclick = () => transactionDetail(tx);
    details.append(open); row.append(title, amount, date, statusCell, details);
    return row;
  }));
}
async function loadTransactions() {
  const id = ++state.request.transactions;
  $("refresh-transactions").disabled = true;
  $("transaction-state").textContent = "در حال دریافت تراکنش‌ها…";
  $("transaction-table").hidden = true;
  $("transaction-count").textContent = "";
  $("transaction-summary").replaceChildren();
  state.transactions = null;
  try {
    const result = await banking("transactions", state.thread);
    if (id !== state.request.transactions) return;
    state.transactions = result.transactions;
    summary(state.transactions);
    renderTransactions();
  } catch {
    if (id === state.request.transactions) $("transaction-state").textContent = "دریافت تراکنش‌ها ممکن نشد. دوباره به‌روزرسانی کنید.";
  } finally {
    if (id === state.request.transactions) $("refresh-transactions").disabled = false;
  }
}
$("refresh-transactions").onclick = () => { loadTransactions(); loadRecipients(); };
["transaction-search", "transaction-type", "transaction-status", "transaction-date"].forEach(id =>
  $(id).addEventListener("input", renderTransactions));

function renderCards() {
  $("cards").replaceChildren(...state.cards.map(card => {
    const button = element("button", "bank-card");
    button.type = "button";
    button.setAttribute("aria-pressed", String(state.card?.resource.reference === card.resource.reference));
    const top = element("span", "card-top");
    top.append(element("strong", "", "کارت بانکی"), element("i", "card-chip"));
    const number = element("strong", "card-number", mask(card.resource.display)); number.dir = "ltr";
    const bottom = element("span", "card-bottom");
    bottom.append(element("small", "", "دارنده: کاربر آزمایشی"), element("span", "badge", "فعال"));
    const available = element("span", "card-balance");
    available.append(element("span", "", money(card.balance_irr)), element("span", "card-action", "جزئیات کارت"));
    button.append(top, number, bottom, available);
    button.onclick = () => showCard(card);
    return button;
  }));
}
async function showCard(card) {
  const id = ++state.request.card;
  state.card = card;
  renderCards();
  $("card-detail").hidden = false;
  $("card-fields").replaceChildren(...fields([
    ["کارت", mask(card.resource.display)], ["حساب متصل", mask(card.linked_account)],
    ["موجودی قابل برداشت", money(card.balance_irr)], ["وضعیت کارت", "فعال"]
  ]).children);
  $("card-history").replaceChildren();
  $("card-history-state").textContent = "در حال دریافت تراکنش‌های کارت…";
  try {
    const result = await banking("transactions", state.thread, card.resource.reference);
    if (id !== state.request.card) return;
    $("card-history-state").textContent = result.transactions.length ? "" : "تراکنش اخیری برای این کارت ثبت نشده است.";
    $("card-history").replaceChildren(...result.transactions.map(tx => {
      const item = element("li"), button = element("button", "button outline compact", "جزئیات");
      button.type = "button"; button.onclick = () => transactionDetail(tx);
      item.append(element("span", "", (transactionTypes[tx.transaction_type] || "تراکنش بانکی") +
        " · " + money(tx.amount_irr) + " · " + labelStatus(tx.status) + " "), button);
      return item;
    }));
  } catch {
    if (id === state.request.card) $("card-history-state").textContent = "دریافت تراکنش‌های کارت ممکن نشد.";
  }
}
async function loadCards() {
  const id = ++state.request.cards;
  state.request.card++;
  state.card = null;
  $("refresh-cards").disabled = true;
  $("cards").replaceChildren();
  $("card-detail").hidden = true;
  $("cards-state").textContent = "در حال دریافت کارت‌ها…";
  try {
    const result = await banking("cards", state.thread);
    if (id !== state.request.cards) return;
    state.cards = result.cards;
    $("cards-state").textContent = state.cards.length ? "" : "کارت فعالی برای این نمایه ثبت نشده است.";
    renderCards();
  } catch {
    if (id === state.request.cards) $("cards-state").textContent = "دریافت کارت‌ها ممکن نشد. دوباره به‌روزرسانی کنید.";
  } finally {
    if (id === state.request.cards) $("refresh-cards").disabled = false;
  }
}
$("refresh-cards").onclick = () => { loadCards(); loadRecipients(); };

function renderSms() {
  const inbox = $("sms-list"), detail = $("sms-detail"), latest = state.sms[0];
  const unread = state.sms.filter(msg => !msg.read).length;
  $("sms-count").hidden = !unread;
  $("sms-count").textContent = faNumber.format(unread);
  $("inbox-count").textContent = faNumber.format(unread) + " خوانده‌نشده";
  $("sms-preview").textContent = latest ? "آخرین رمز آزمایشی: " + faNumber.format(latest.code).replace("٬", "")
    : "پیام جدیدی دریافت نشده است.";
  if (!latest) {
    empty(inbox, "sms", "صندوق پیامک خالی است.");
    empty(detail, "lock", "با شبیه‌سازی دریافت پیامک، پیام آزمایشی اینجا نمایش داده می‌شود.");
    return;
  }
  inbox.replaceChildren(...state.sms.map(msg => {
    const option = element("button", msg.read ? "sms-entry" : "sms-entry unread"), glyph = element("span", "suggestion-icon mint"), copy = element("span");
    option.type = "button"; option.setAttribute("aria-pressed", String(state.selectedSms === msg));
    glyph.append(icon("sms")); copy.append(element("strong", "", msg.sender),
      element("small", "", (msg.read ? "خوانده‌شده" : "خوانده‌نشده") + " · " + faTime.format(msg.received)),
      element("small", "", "رمز آزمایشی " + faNumber.format(msg.code).replace("٬", "")));
    copy.append(element("span", msg.event ? "badge good" : "badge", msg.event ? "رمز تراکنش" : "پیام نمایشی"));
    option.append(glyph, copy);
    option.onclick = () => {
      msg.read = true;
      state.selectedSms = msg;
      const index = state.sms.indexOf(msg);
      renderSms();
      inbox.children[index]?.focus();
    };
    return option;
  }));
  const selected = state.selectedSms;
  if (!selected) {
    empty(detail, "sms", "برای خواندن پیام، آن را از فهرست انتخاب کنید.");
    return;
  }
  const content = element("article", "sms-message");
  content.append(element("h2", "", selected.sender), element("small", "", faDate.format(selected.received)),
    element("p", "", "رمز یک‌بارمصرف آزمایشی شما"),
    element("strong", "sms-code", faNumber.format(selected.code).replace("٬", "")),
    element("p", "sms-message-note", selected.event
      ? (selected.completed ? "ثبت رمز برای این انتقال تکمیل شده است." : "این رمز فقط به همین درخواست انتقال مربوط است.")
      : "پیام نمایشی · قابل استفاده برای تأیید انتقال نیست."));
  if (selected.event && !selected.completed) {
    const form = element("form", "otp-form");
    const code = element("input");
    code.type = "text"; code.inputMode = "numeric"; code.autocomplete = "one-time-code";
    code.dir = "ltr"; code.maxLength = 6; code.required = true; code.placeholder = "رمز شش‌رقمی";
    code.setAttribute("aria-label", "رمز شش‌رقمی");
    const submit = element("button", "button primary", "ثبت رمز"); submit.type = "submit";
    const feedback = element("p", "error"); feedback.setAttribute("role", "status");
    form.append(code, submit);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const entered = searchable(code.value);
      if (!/^[0-9]{6}$/.test(entered)) { feedback.textContent = "رمز شش‌رقمی را وارد کنید."; return; }
      if (state.sending) return;
      state.sending = submit.disabled = true;
      try {
        const {operation_id, detail_revision, challenge_id} = selected.event;
        const reply = await chatEvent(selected.thread, {type: "SUBMIT_MOCK_OTP", operation_id,
          detail_revision, challenge_id, code: entered});
        feedback.textContent = reply.message;
        code.value = "";
        if (reply.response_type === "RESULT") {
          selected.completed = true;
          state.thread = selected.thread;
          renderSms();
          location.hash = "#chat";
        }
      } catch {
        feedback.textContent = "رمز به انتقال جاری تعلق ندارد یا ارتباط با سرویس برقرار نشد.";
      } finally {
        state.sending = submit.disabled = false;
      }
    });
    content.append(form, feedback);
  }
  detail.replaceChildren(content);
}
function receiveDemoSms(message) {
  state.sms.unshift({...message, read: false});
  state.sms = state.sms.slice(0, 25);
  renderSms();
  toast("یک پیامک آزمایشی دریافت شد.");
}
$("generate-sms").onclick = () => {
  const code = 100000 + crypto.getRandomValues(new Uint32Array(1))[0] % 900000;
  receiveDemoSms({sender: "پیامک آزمایشی نیوشا", code, received: new Date()});
};

function toggleMenu(open) {
  $("app").classList.toggle("menu-open", open);
  $("menu").setAttribute("aria-expanded", String(open));
  $("scrim").hidden = !open;
}
$("menu").onclick = () => toggleMenu($("menu").getAttribute("aria-expanded") !== "true");
$("scrim").onclick = () => { toggleMenu(false); $("menu").focus(); };
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && $("app").classList.contains("menu-open")) {
    toggleMenu(false); $("menu").focus();
  }
});
$("profile-settings").onclick = () => {
  const options = element("div", "profile-options");
  for (const [value, name] of [["demo", "نمایهٔ تک‌کارت"], ["multiple_cards", "نمایهٔ چندکارت"]]) {
    const option = element("button", "button outline", name);
    option.type = "button";
    option.disabled = value === state.fixture;
    option.onclick = () => {
      if (state.sending) { toast("پس از پایان پاسخ، نمایه را تغییر دهید."); return; }
      state.fixture = value;
      $("profile-scope").textContent = name;
      state.threads = []; state.transactions = state.cards = state.card = null;
      state.recipients = []; state.recipientLoad++; state.overviewLoad++; state.overviewCards = [];
      state.sms = []; state.selectedSms = null;
      renderSms();
      for (const key of Object.keys(state.request)) state.request[key]++;
      $("refresh-cards").disabled = $("refresh-transactions").disabled = false;
      $("details-dialog").close();
      newConversation();
      navigate();
    };
    options.append(option);
  }
  modal("انتخاب نمایهٔ آزمایشی", options);
};
function renderOverviewBalance() {
  const selected = state.overviewCards.find(card => card.resource.reference === $("overview-card-picker").value)
    || state.overviewCards[0];
  $("overview-balance").textContent = selected ? money(selected.balance_irr) : "—";
  $("overview-card-mask").textContent = selected ? mask(selected.resource.display) : "—";
  $("overview-account-mask").textContent = selected ? mask(selected.linked_account) : "—";
  $("overview-card-count").textContent = faNumber.format(state.overviewCards.length);
  $("overview-account").textContent = selected ? "ماندهٔ حساب متصل به کارت " + mask(selected.resource.display)
    : "کارت فعالی برای نمایش موجودی پیدا نشد.";
}
async function loadOverview() {
  const id = ++state.overviewLoad;
  const picker = $("overview-card-picker");
  const previous = picker.value;
  $("refresh-overview").disabled = true;
  $("overview-account").textContent = "در حال دریافت موجودی…";
  $("overview-activity-state").textContent = "در حال دریافت تراکنش‌ها…";
  for (const field of ["overview-balance", "overview-card-mask", "overview-account-mask", "overview-card-count"]) {
    $(field).textContent = "—";
  }
  $("overview-activity").replaceChildren();
  picker.hidden = true;
  const thread = state.thread;
  const [cards, activity] = await Promise.allSettled([banking("cards", thread), banking("transactions", thread)]);
  if (id !== state.overviewLoad) return;
  $("refresh-overview").disabled = false;
  if (cards.status === "fulfilled") {
    state.overviewCards = cards.value.cards;
    picker.replaceChildren(...state.overviewCards.map(card => {
      const option = element("option", "", mask(card.resource.display));
      option.value = card.resource.reference;
      return option;
    }));
    if (state.overviewCards.some(card => card.resource.reference === previous)) picker.value = previous;
    picker.hidden = state.overviewCards.length < 2;
    renderOverviewBalance();
  } else {
    state.overviewCards = [];
    $("overview-account").textContent = "دریافت موجودی ممکن نشد؛ دوباره به‌روزرسانی کنید.";
  }
  if (activity.status !== "fulfilled") {
    $("overview-activity-state").textContent = "دریافت تراکنش‌ها ممکن نشد.";
    return;
  }
  const recent = activity.value.transactions.slice(0, 4);
  $("overview-activity-state").textContent = recent.length ? "" : "تراکنش اخیری ثبت نشده است.";
  $("overview-activity").replaceChildren(...recent.map(tx => {
    const row = element("li"), button = element("button", "overview-transaction");
    button.type = "button";
    const glyph = element("span", "suggestion-icon mint"), info = element("span", "overview-tx-info");
    const total = element("span", "overview-tx-total");
    glyph.append(icon("history"));
    info.append(element("strong", "", transactionTypes[tx.transaction_type] || "تراکنش بانکی"),
      element("small", "", faDate.format(new Date(tx.timestamp)) + " · " + mask(tx.masked_resource)));
    total.append(element("strong", "", money(tx.amount_irr)), badge(tx.status));
    button.append(glyph, info, total);
    button.onclick = () => transactionDetail(tx);
    row.append(button);
    return row;
  }));
}
$("refresh-overview").onclick = loadOverview;
$("overview-card-picker").addEventListener("change", renderOverviewBalance);

function navigate() {
  const requested = location.hash.slice(1);
  state.page = Object.hasOwn(pages, requested) ? requested : "overview";
  for (const key of Object.keys(pages)) $("page-" + key).hidden = key !== state.page;
  document.querySelectorAll("[data-page]").forEach(link => {
    if (link.dataset.page === state.page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  $("location").textContent = pages[state.page];
  toggleMenu(false);
  if (state.page === "overview") loadOverview();
  if (state.page === "transactions") { loadTransactions(); loadRecipients(); }
  if (state.page === "cards") { loadCards(); loadRecipients(); }
  if (state.page === "sms") renderSms();
  window.scrollTo(0, 0);
}
async function chatEvent(thread, body) {
  const active = await session(thread);
  const reply = await request("/api/v1/chat/events", {session: active,
    body: {...body, request_id: crypto.randomUUID(), session_id: active.session_id}});
  thread.version = reply.state_version;
  thread.diagnostics = reply.diagnostics || null;
  appendChat(thread, reply.response_type === "RESULT" ? "operation" : "clarification", reply.message);
  if (reply.response_type === "RESULT" && thread === state.thread && ["cards", "transactions"].includes(state.page)) {
    loadRecipients();
  }
  return reply;
}
async function loadRecipients() {
  const id = ++state.recipientLoad;
  const statuses = [$("recipient-state"), $("saved-destination-state")];
  for (const status of statuses) status.textContent = "در حال دریافت گیرندگان…";
  $("recipients").replaceChildren();
  $("saved-destination-cards").replaceChildren();
  try {
    const data = await banking("recipients", state.thread);
    if (id !== state.recipientLoad) return;
    state.recipients = data.recipients;
    renderRecipients();
    $("saved-destination-state").textContent = data.recipients.length ? "" : "هنوز کارت مقصدی از انتقال موفق ثبت نشده است.";
    $("saved-destination-cards").replaceChildren(...data.recipients.map(item => recipientCard(item, true)));
  } catch {
    if (id === state.recipientLoad) {
      for (const status of statuses) status.textContent = "دریافت گیرندگان ممکن نشد.";
    }
  }
}
function renderRecipients() {
  const query = searchable($("recipient-search").value);
  const entries = state.recipients.filter(item => searchable(item.name + " " + item.mask).includes(query));
  $("recipient-state").textContent = entries.length ? "" : "گیرنده‌ای متناسب با جست‌وجو یافت نشد.";
  $("recipients").replaceChildren(...entries.map(item => recipientCard(item)));
}
function recipientCard(item, saved = false) {
    const card = element("article", "recipient-card"), head = element("div", "inspection-card-head");
    const identity = element("div");
    identity.append(element("strong", "", (saved && item.cardholder_name) || item.name),
      element("p", "inspection-note", mask(item.mask)));
    head.append(identity);
    if (!saved) head.append(badge(item.last_status));
    card.append(head);
    if (state.recipients.filter(row => row.alias === item.alias).length > 1) {
      card.append(element("p", "inspection-note", "چند کارت با همین نام در سوابق وجود دارد."));
    }
    if (saved) {
      if (item.bank_name) card.append(element("p", "inspection-note", item.bank_name));
      if (item.last_success_at) card.append(element("p", "inspection-note", "آخرین انتقال موفق " +
        faDate.format(new Date(item.last_success_at))));
    } else {
      card.append(element("p", "inspection-note", faNumber.format(item.transaction_count) + " تراکنش · " +
        faDate.format(new Date(item.last_at))));
    }
    const choose = element("button", "button outline compact", "انتقال به این گیرنده");
    choose.type = "button";
    choose.onclick = async () => {
      if (state.sending) return;
      state.sending = choose.disabled = true;
      try {
        await chatEvent(state.thread, {type: "START_TRANSFER", recipient_reference: item.reference});
        location.hash = "#chat";
      } catch {
        toast("برای شروع انتقال جدید، ابتدا درخواست جاری را کامل یا لغو کنید.");
      } finally {
        state.sending = choose.disabled = false;
      }
    };
    card.append(choose);
    return card;
}
$("recipient-search").addEventListener("input", renderRecipients);

const capabilityDescriptions = {
  BALANCE_INQUIRY: ["استعلام موجودی", "خواندن ماندهٔ کارت یا حساب"],
  ACCOUNT_CARD_INQUIRY: ["استعلام حساب و کارت", "بررسی کارت، حساب یا سابقهٔ تراکنش"],
  CARD_TO_CARD_TRANSFER: ["کارت‌به‌کارت", "درخواست انتقال وجه میان دو کارت"],
  ACCOUNT_TO_ACCOUNT_TRANSFER: ["انتقال حساب‌به‌حساب", "درخواست انتقال وجه میان دو حساب"],
  BANKING_QUESTION: ["پرسش بانکی", "درخواست اطلاعات عمومی بانکداری"]
};
const diagnosticLabels = {
  AFFIRM: "پذیرش", DENY: "رد درخواست", PROVIDE_INFORMATION: "ارائهٔ اطلاعات",
  CORRECT_INFORMATION: "اصلاح اطلاعات", CANCEL_TASK: "لغو", RESUME_TASK: "ادامهٔ وظیفه",
  GRATITUDE: "قدردانی", READ_OFFER: "پذیرش بررسی", RESOURCE_SELECTION: "انتخاب منبع بانکی",
  AMOUNT: "تعیین مبلغ", DESTINATION: "تعیین مقصد", SOURCE: "انتخاب مبدأ",
  RECIPIENT_SELECTION: "انتخاب گیرنده", CONFIRM: "تأیید انتقال", OTP: "ثبت رمز",
  PREPARED: "آماده‌شده", CONFIRMED: "تأییدشده", VERIFIED: "بررسی‌شده", SUCCEEDED: "انجام‌شده",
  AWAITING_OTP: "در انتظار رمز", CORRECTION_PENDING: "در انتظار اصلاح", AUTHORIZED: "مجاز برای اجرا", STATUS: "بررسی نتیجه",
  UNCERTAIN: "نتیجه نامشخص",
  PENDING: "در صف", ACTIVE: "در حال پردازش", AWAITING_SELECTION: "در انتظار رفع ابهام",
  AWAITING_CONFIRMATION: "در انتظار تأیید", COMPLETED: "تکمیل‌شده", FAILED: "ناموفق",
  UNAVAILABLE: "در دسترس نیست", CANCELLED: "لغوشده", DETECTED: "تشخیص داده شد",
  EXTRACTED: "استخراج‌شده", RESOLVED: "تطبیق داده شد", VALIDATED: "اعتبارسنجی‌شده",
  REJECTED: "ردشده", UNRESOLVED: "مبهم یا حل‌نشده", OK: "موفق",
  NEURAL: "مدل عصبی", DETERMINISTIC: "تجزیه‌گر قطعی", CONTEXTUAL: "زمینهٔ گفت‌وگو",
  BANKING_MCP: "دادهٔ تأییدشدهٔ سرویس بانکی", card: "کارت", account: "حساب"
};
const unknownDiagnostic = "در دسترس نیست";
function diagnosticValue(value) {
  return value === null || value === undefined || value === "" ? unknownDiagnostic
    : String(value).replace(/(?:[0-9۰-۹٠-٩][ \t-]?){11,}[0-9۰-۹٠-٩]/g,
      match => "•••• " + match.replace(/[ \t-]/g, "").slice(-4));
}
function diagnosticLabel(value) {
  return diagnosticLabels[value] || diagnosticValue(value);
}
function diagnosticNumber(value) {
  return Number.isFinite(value) ? new Intl.NumberFormat("fa-IR", {maximumFractionDigits: 4}).format(value)
    : unknownDiagnostic;
}
function diagnosticSpan(value) {
  return Array.isArray(value) && value.length === 2
    ? diagnosticNumber(value[0]) + " تا " + diagnosticNumber(value[1]) : unknownDiagnostic;
}
function inspectionStage(title) {
  const section = element("section", "inspection-stage");
  section.append(element("h3", "", title));
  return section;
}
function inspectionCode(value) {
  const code = element("code", "inspection-code", diagnosticValue(value));
  code.dir = "ltr";
  return code;
}
function diagnosticFields(items) {
  return fields(items.map(([label, value]) => [label, diagnosticValue(value)]));
}
function renderInspection(data) {
  const view = $("inspection"), timings = $("inspection-timings");
  view.replaceChildren();
  timings.replaceChildren();
  $("debug").textContent = data ? JSON.stringify(data, null, 2) : "";
  if (!data) return;

  const intent = inspectionStage("تشخیص قصد");
  intent.append(element("p", "inspection-note", "پیام کاربر"),
    element("blockquote", "", diagnosticValue(data.original_message)));
  if (data.analysis_reused && data.analysis_message) {
    intent.append(element("p", "inspection-note", "پیام مبنای تحلیل و بازه‌های متن"),
      element("blockquote", "", diagnosticValue(data.analysis_message)),
      element("p", "inspection-note", "قصدها و وظایف زیر از تحلیل پیام قبلی باقی مانده‌اند."));
  }
  intent.append(element("p", "inspection-note",
    "امتیازهای مدل کالیبره نشده‌اند. قصد اصلی، بالاترین امتیاز میان قصدهای منتخب است."));
  const intents = element("div", "inspection-grid");
  for (const [key, [title, description]] of Object.entries(capabilityDescriptions)) {
    const selected = data.intent_labels?.includes(key);
    const card = element("article", "inspection-card" + (selected ? " is-selected" : ""));
    const head = element("div", "inspection-card-head");
    const selection = selected ? (data.primary_intent === key ? "قصد اصلی" : "قصد فرعی")
      : data.intent_scores?.[key] == null ? unknownDiagnostic : "انتخاب نشده";
    head.append(element("strong", "", title), element("span", "badge" + (selected ? " good" : ""), selection));
    card.append(head, inspectionCode(key), element("p", "inspection-note", description),
      diagnosticFields([["امتیاز مدل", diagnosticNumber(data.intent_scores?.[key])],
                        ["آستانهٔ تصمیم", diagnosticNumber(data.intent_thresholds?.[key])]]));
    intents.append(card);
  }
  intent.append(intents);
  view.append(intent);

  const entities = inspectionStage("استخراج موجودیت");
  const extracted = data.entities || [];
  if (!extracted.length) entities.append(element("p", "inspection-note", "موجودیت استخراج‌شده‌ای گزارش نشده است."));
  const entityGrid = element("div", "inspection-grid");
  for (const item of extracted) {
    const card = element("article", "inspection-card");
    card.append(element("strong", "", "استخراج‌شده"), inspectionCode(item.entity_type),
      diagnosticFields([["مقدار اصلی", item.original_value], ["مقدار نرمال‌شده", item.normalized_value],
        ["بازهٔ متن اصلی", diagnosticSpan(item.original_span)], ["منبع", diagnosticLabel(item.extraction_source)],
        ["اعتبارسنجی", diagnosticLabel(item.validation_status)]]));
    entityGrid.append(card);
  }
  entities.append(entityGrid);
  view.append(entities);

  const tasks = inspectionStage("تجزیهٔ وظایف و تطبیق بانکی");
  if (!data.tasks?.length) tasks.append(element("p", "inspection-note", "وظیفه‌ای ثبت نشده است."));
  for (const task of data.tasks || []) {
    const candidate = task.candidate;
    const resolution = task.resolution;
    const card = element("article", "inspection-card inspection-task");
    const header = element("div", "inspection-card-head");
    const taskName = candidate.task_type === "RECENT_TRANSACTION_INQUIRY" ? "خواندن تراکنش اخیر"
      : capabilityDescriptions[candidate.intent]?.[0] || diagnosticValue(candidate.task_type);
    header.append(element("strong", "", taskName),
      element("span", "badge" + (task.status === "COMPLETED" ? " good" : task.status === "FAILED" ? " bad" : ""),
        diagnosticLabel(task.status)));
    card.append(header, inspectionCode(candidate.task_type), element("blockquote", "", diagnosticValue(task.source_text)),
      diagnosticFields([["قابلیت", capabilityDescriptions[candidate.intent]?.[0]],
        ["عملیات مورد انتظار", candidate.expected_operation], ["بازهٔ متن", diagnosticSpan(candidate.source_span)],
        ["ترتیب درخواستی", diagnosticNumber(candidate.requested_order)],
        ["موجودیت‌های مرتبط", candidate.entity_ids?.map(id => {
          const entity = extracted.find(item => item.entity_id === id);
          return entity ? entity.entity_type + " · " + diagnosticValue(entity.original_value) : id;
        }).join("، ") || "ندارد"],
        ["وابستگی‌ها", candidate.depends_on?.join("، ") || "ندارد"]]));
    card.append(element("h4", "", "تطبیق منبع بانکی"));
    card.append(diagnosticFields([["وضعیت تطبیق", diagnosticLabel(resolution?.status)],
      ["کارت یا حساب انتخاب‌شده", resolution?.display],
      ["منبع", resolution?.used_dialogue_selection ? "انتخاب در گفت‌وگو و بررسی بانکی" : diagnosticLabel(resolution?.source)],
      ["بررسی مالکیت", diagnosticLabel(resolution?.ownership_validation)],
      ["گزینه‌های در انتظار انتخاب", resolution?.options?.join("، ")],
      ["کارت یا حساب مقصد", resolution?.destination_display],
      ["گیرندهٔ تطبیق‌یافته", resolution?.recipient_display]]));
    tasks.append(card);
  }
  view.append(tasks);

  const operation = inspectionStage("چرخهٔ عملیات مالی");
  if (data.dialogue_context) operation.append(diagnosticFields([
    ["کنترل گفت‌وگو", diagnosticLabel(data.dialogue_context.control)],
    ["قابلیت انتخاب‌شده", capabilityDescriptions[data.dialogue_context.selected_capability]?.[0]],
    ["وظیفهٔ فعال", data.dialogue_context.active_task], ["پاسخ مورد انتظار", diagnosticLabel(data.dialogue_context.expected)],
    ["در صف", data.dialogue_context.pending_tasks?.join("، ") || "ندارد"],
    ["معلق", data.dialogue_context.suspended_tasks?.join("، ") || "ندارد"]
  ]));
  if (!data.operation) operation.append(element("p", "inspection-note", "برای این نوبت عملیات مالی ثبت نشده است."));
  else {
    const op = data.operation;
    operation.append(diagnosticFields([["شناسهٔ عملیات", op.operation_id], ["نوع", op.operation_type],
      ["مبلغ (تومان)", op.amount_toman], ["مبلغ داخلی (ریال)", op.amount_irr],
      ["مبدأ", op.source_display], ["مقصد", op.destination_display], ["نسخهٔ جزئیات", op.detail_revision],
      ["اعتبارسنجی", diagnosticLabel(op.validation_status)], ["تأیید", diagnosticLabel(op.confirmation_status)],
      ["رمز یک‌بارمصرف", diagnosticLabel(op.otp_status)], ["اجرا", diagnosticLabel(op.execution_status)],
      ["تطبیق نتیجه", diagnosticLabel(op.reconciliation_status)]]));
  }
  view.append(operation);

  timings.append(diagnosticFields([["مدل", data.model_identifier], ["بازبینی مدل", data.model_revision],
    ["استنتاج (میلی‌ثانیه)", diagnosticNumber(data.inference_ms)],
    ["تجزیهٔ وظایف (میلی‌ثانیه)", diagnosticNumber(data.task_parser_ms)],
    ["هماهنگی، شامل فراخوانی بانکی (میلی‌ثانیه)", diagnosticNumber(data.orchestration_ms)],
    ["مجموع ارتباط بانکی (میلی‌ثانیه)", diagnosticNumber(data.mcp_ms)],
    ["کل نوبت (میلی‌ثانیه)", diagnosticNumber(data.turn_ms)]]));
  for (const task of data.tasks || []) {
    const result = task.result;
    const entries = [["وضعیت وظیفه", diagnosticLabel(task.status)], ["نسخه", task.version],
      ["آخرین فراخوانی وظیفه (میلی‌ثانیه)", diagnosticNumber(task.mcp_ms)],
      ["نتیجهٔ بانکی", diagnosticLabel(result?.status)]];
    if (result?.balance_irr != null) entries.push(["موجودی", money(result.balance_irr)]);
    if (result?.transactions?.length) entries.push(["نتیجهٔ تراکنش", result.transactions.map(tx =>
      money(tx.amount_irr) + " · " + labelStatus(tx.status)).join("، ")]);
    timings.append(diagnosticFields(entries));
  }
}

window.addEventListener("hashchange", navigate);
newConversation();
renderSms();
navigate();
