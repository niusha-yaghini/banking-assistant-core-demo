/* Exercise the buildless dashboard actions against the running local application.
 * This lightweight DOM harness checks behavior, not browser layout.
 */
import assert from "node:assert/strict";
import {webcrypto} from "node:crypto";
import {readFile} from "node:fs/promises";
import vm from "node:vm";

class Element {
  constructor() {
    this.children = [];
    this.attrs = new Map();
    this.listeners = new Map();
    this.text = "";
    this.value = "";
    this.hidden = false;
    this.dataset = {};
    const classes = new Set();
    this.classList = {
      toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name),
      contains: name => classes.has(name)
    };
  }
  set textContent(text) { this.text = text; this.children = []; }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(""); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.text = ""; this.children = nodes; }
  setAttribute(key, value) { this.attrs.set(key, value); }
  getAttribute(key) { return this.attrs.get(key); }
  removeAttribute(key) { this.attrs.delete(key); }
  addEventListener(type, callback) { this.listeners.set(type, callback); }
  trigger(type) { return this.listeners.get(type)?.({preventDefault() {}}); }
  showModal() { this.open = true; }
  close() { this.open = false; }
  focus() {}
}

const html = await readFile(new URL("../niusha/chat.html", import.meta.url), "utf8");
const nodes = new Map([...html.matchAll(/id="([^"]+)"/g)].map(m => [m[1], new Element()]));
const prompts = [...html.matchAll(/data-prompt="([^"]+)"/g)].map(m => {
  const prompt = new Element();
  prompt.dataset.prompt = m[1];
  return prompt;
});
const nav = [...html.matchAll(/data-page="([^"]+)"/g)].map(m => {
  const link = new Element();
  link.dataset.page = m[1];
  return link;
});
const id = name => nodes.get(name);
const location = {hash: "#chat"};
const listeners = new Map();
let requests = 0;
const origin = process.env.NIUSHA_UI_URL || "http://127.0.0.1:8765";
const context = vm.createContext({
  document: {
    getElementById: id,
    createElement: () => new Element(),
    createElementNS: () => new Element(),
    querySelectorAll: selector => selector === "[data-prompt]" ? prompts : nav,
    addEventListener() {}
  },
  window: {addEventListener: (type, handler) => listeners.set(type, handler), scrollTo() {}},
  location, crypto: webcrypto, URLSearchParams, clearTimeout,
  setTimeout: (handler, ms) => setTimeout(handler, ms).unref(),
  fetch: (path, options) => { requests++; return fetch(origin + path, options); }
});
vm.runInContext(await readFile(new URL("../niusha/dashboard.js", import.meta.url), "utf8"), context);
function route(name) {
  location.hash = "#" + name;
  listeners.get("hashchange")();
  assert.equal(id("page-" + name).hidden, false);
  assert.equal(nav.find(item => item.dataset.page === name).getAttribute("aria-current"), "page");
}
async function ready(check, message) {
  for (let i = 0; i < 100; i++) {
    if (check()) return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  assert.fail(message);
}
if (process.env.NIUSHA_SAVED_CARDS_UI === "1") {
  route("cards");
  await ready(() => id("cards").children.length === 1, "Owned card did not render");
  const destinations = id("saved-destination-cards");
  await ready(() => destinations.children.some(card => card.textContent.includes("۴۴۴۴")),
    "The new saved destination card did not render");
  const matching = destinations.children.filter(card => card.textContent.includes("۴۴۴۴"));
  assert.equal(matching.length, 1);
  const [destination] = matching;
  assert.match(destination.textContent, /علی احمدی/);
  assert.match(destination.textContent, /آخرین انتقال موفق/);
  assert.doesNotMatch(id("cards").textContent, /۴۴۴۴/);
  assert.doesNotMatch(destinations.textContent, /5555555555554444/);
  await destination.children.at(-1).onclick();
  assert.match(id("messages").textContent, /مبلغ/);
  console.log("Saved destinations UI smoke passed for rendering, ownership separation, and reuse.");
  process.exit(0);
}
if (process.env.NIUSHA_EXPANDED_CARDS_UI === "1") {
  route("cards");
  await ready(() => id("cards").children.length === 6, "Expected the original card and five added cards");
  const cardSuffixes = ["۱۲۰۰", "۶۱۰۱", "۶۱۰۲", "۶۱۰۳", "۶۱۰۴", "۶۱۰۵"];
  const linkedBalance = id("cards").children[0].children.at(-1).children[0].textContent;
  for (const suffix of cardSuffixes) {
    const card = id("cards").children.find(node => node.textContent.includes(suffix));
    assert.ok(card, `Card ending in ${suffix} did not render`);
    assert.equal(card.children.at(-1).children[0].textContent, linkedBalance);
    await card.onclick();
    const selected = id("cards").children.filter(node => node.getAttribute("aria-pressed") === "true");
    assert.equal(selected.length, 1);
    assert.match(selected[0].textContent, new RegExp(suffix));
    assert.match(id("card-fields").textContent, new RegExp(suffix));
    assert.match(id("card-fields").textContent, /۱۱۰۰/);
    assert.equal(id("card-history").children.length > 0, suffix === cardSuffixes[0]);
  }
  console.log("Expanded My Cards smoke passed for all six cards, their details, and history.");
  process.exit(0);
}
if (process.env.NIUSHA_TRANSFER_UI === "1") {
  async function send(text) {
    id("message").value = text;
    await id("chat").trigger("submit");
  }
  await send("۵۰ هزار تومن برای علی بزن");
  assert.match(id("messages").textContent, /۵۰٬۰۰۰ تومان/);
  await send("آره تأیید می‌کنم");
  assert.match(id("messages").textContent, /صندوق پیامک/);
  route("sms");
  assert.equal(id("sms-count").textContent, "۱");
  id("sms-list").children[0].onclick();
  const form = id("sms-detail").children[0].children.find(node => node.listeners.has("submit"));
  assert.ok(form);
  form.children[0].value = String(vm.runInContext("state.selectedSms.code", context));
  await form.trigger("submit");
  assert.match(id("messages").textContent, /انتقال ۵۰٬۰۰۰ تومان انجام شد/);
  route("transactions");
  await ready(() => id("recipients").children.length > 0, "Previous recipients did not render");
  assert.match(id("recipients").textContent, /علی رضایی/);
  console.log("Dashboard transfer smoke passed with authoritative SMS, OTP and recipient history.");
  process.exit(0);
}
assert.equal(id("page-chat").hidden, false);
route("overview");
await ready(() => id("overview-activity").children.length > 0, "Overview activity did not load");
assert.match(id("overview-balance").textContent, /۳٬۴۰۰٬۰۰۰/);
assert.match(id("overview-account-mask").textContent, /۱۱۰۰/);
assert.equal(id("overview-card-count").textContent, "۱");
const servedStyles = await fetch(origin + "/ui/dashboard.css");
assert.equal(servedStyles.status, 200);
const css = await servedStyles.text();
const faces = [...css.matchAll(/@font-face\s*\{\s*font-family: Shabnam;\s*src: url\("data:font\/woff2;base64,([A-Za-z0-9+/=]+)"\) format\("woff2"\);\s*font-style: normal;\s*font-weight: (\d+);/g)];
assert.deepEqual(faces.map(face => Number(face[2])), [400, 500, 700]);
for (const [, encoded] of faces) {
  assert.equal(Buffer.from(encoded, "base64").subarray(0, 4).toString("ascii"), "wOF2");
}
assert.match(css, /font: 100%\/1\.8 Shabnam;/);
route("chat");

prompts[0].trigger("click");
await id("chat").trigger("submit");
assert.match(id("messages").textContent, /۲۵۰٬۰۰۰.*۳٬۴۰۰٬۰۰۰/);
route("transactions");
await ready(() => !id("transaction-table").hidden, "PostgreSQL transactions did not render");
assert.ok(id("transaction-rows").children.length >= 2);
await ready(() => id("recipients").children.length > 0, "Previous recipients did not load");
assert.match(id("recipients").textContent, /علی رضایی/);
id("transaction-status").value = "FAILED";
id("transaction-status").trigger("input");
assert.equal(id("transaction-table").hidden, true);
id("transaction-status").value = "";
id("transaction-status").trigger("input");
id("transaction-search").value = "۷۵۰۰۰";
id("transaction-search").trigger("input");
assert.equal(id("transaction-rows").children.length, 1);
id("transaction-rows").children[0].children[4].children[0].onclick();
assert.equal(id("details-dialog").open, true);
id("details-dialog").close();

route("cards");
await ready(() => id("cards").children.length === 1, "Owned card did not render");
await id("cards").children[0].onclick();
assert.match(id("card-fields").textContent, /۱۱۰۰/);
assert.ok(id("card-history").children.length >= 2);
route("sms");
assert.equal(id("sms-count").hidden, true);
const before = requests;
id("generate-sms").onclick();
assert.equal(id("sms-count").textContent, "۱");
assert.match(id("sms-preview").textContent, /[۰-۹]{6}$/);
const code = vm.runInContext("state.sms[0].code", context);
assert.ok(Number.isInteger(code) && code >= 100000 && code <= 999999);
id("sms-list").children[0].onclick();
assert.equal(id("sms-count").hidden, true);
assert.match(id("sms-detail").textContent, /رمز یک‌بارمصرف آزمایشی/);
assert.equal(requests, before);
id("menu").onclick();
assert.equal(id("menu").getAttribute("aria-expanded"), "true");
route("chat");
assert.equal(id("menu").getAttribute("aria-expanded"), "false");
assert.match(id("messages").textContent, /۲۵۰٬۰۰۰/);
id("new-chat").onclick();
assert.doesNotMatch(id("messages").textContent, /۲۵۰٬۰۰۰/);
assert.equal(id("conversations").children.length, 1);
id("profile-settings").onclick();
id("dialog-content").children[0].children[1].onclick();
route("overview");
await ready(() => id("overview-card-picker").children.length === 2, "Multi-card selector did not load");
assert.equal(id("overview-card-picker").hidden, false);
id("overview-card-picker").value = id("overview-card-picker").children[1].value;
id("overview-card-picker").trigger("change");
assert.match(id("overview-balance").textContent, /۳۳٬۰۰۰/);
route("chat");
id("message").value = "می‌خوام بدونم بعد از خرید دیروز چقدر تو کارتم مونده.";
await id("chat").trigger("submit");
const latest = id("messages").children.at(-1);
const options = latest.children.at(-1).children[0].children[1];
assert.equal(options.children.length, 2);
id("chat").requestSubmit = () => id("chat").trigger("submit");
options.children[1].onclick();
await ready(() => /۳۳٬۰۰۰/.test(id("messages").textContent), "Ordinal selection did not resume the read");
console.log("Dashboard interaction smoke passed for chat, filters/details, owned cards, SMS and menu.");
