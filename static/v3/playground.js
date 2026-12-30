'use strict';
// M08: persistent chat, scoped graph, semantic lab and read-only memory inspector.
const $ = id => document.getElementById(id);
const statusNode=$('v3-status'), environmentNode=$('v3-environment'), feedbackNode=$('v3-feedback'), refreshButton=$('v3-refresh');
const historyStatus=$('v3-history-status'), newChat=$('v3-new-chat'), chatList=$('v3-chat-list'), moreChats=$('v3-more-chats');
const rename=$('v3-rename'), titleInput=$('v3-title'), saveTitle=$('v3-save-title');
const composer=$('v3-message'), send=$('v3-send'), runStatus=$('v3-run-status'), runEvents=$('v3-run-events');
let activeRunRef=null,evaluationRows=[];
let agentReady=false, bankingReady=false, runPending=false, watcher=null, pendingDraft=null, inspectedRun=null, exporting=false;
const graph=window.NiushaGraph;
const mockData=$('v3-mock-data'), mockStatus=$('v3-mock-status'), mockRefresh=$('v3-mock-refresh');
const semanticLab=$('v3-semantic-lab'),semanticInput=$('v3-semantic-input'),semanticStatus=$('v3-semantic-status'),semanticJSON=$('v3-semantic-json');
let memoryReady=false,memorySerial=0;
let interactionReady=false,pendingInteractions=new Set(),interactionExpiryTimer=null;
let financialReady=false,financialSerial=0,financialSelected=null;
const financialPanel=$('v3-financial-panel'),financialDetail=$('v3-financial-detail'),financialStatus=$('v3-financial-status');
const memoryPanel=$('v3-memory-panel'),memoryJSON=$('v3-memory-json'),memoryStatus=$('v3-memory-status'),memoryRefresh=$('v3-memory-refresh');
let computationReady=false,semanticReady=false,semanticBusy=false,semanticSerial=0,semanticPage=null;
const deleteChat=$('v3-delete-chat');
const messageList=$('v3-message-list'), older=$('v3-older'), chatStatus=$('v3-chat-status');
let active=null, conversations=[], nextCursor=null, olderCursor=null, generation=0, listGeneration=0, storageReady=false, sessionReady=false, busy=false;
const messages=Object.freeze({
  foundation_ready:'زیرساخت نسخه سوم آماده است.',
  disabled:'برای فعال کردن نسخه سوم، NIUSHA_V3_ENABLED=true را به فایل .env اضافه و سرور را مجدداً راه‌اندازی کن.',
  invalid_configuration:'تنظیمات V3 معتبر نیست. متغیرهای NIUSHA_V3_* را بررسی کن.',
  not_started:'زیرساخت نسخه سوم هنوز راه‌اندازی نشده است.',
  storage_unavailable:'PostgreSQL در دسترس نیست یا Migration انجام نشده است.'
});
// The SSE stream replays persisted events in sequence. Each invocation has its
// own context window, while total usage includes every invocation in the run.
const runSummary = (() => {
  const number = value => value.toLocaleString('fa-IR', {maximumFractionDigits: 2});
  const time = $('v3-message-time'), elapsed = $('v3-response-time');
  const meter = $('v3-context-meter');
  const clock = new Intl.DateTimeFormat('fa-IR', {
    timeZone:'Asia/Tehran', hour:'2-digit', minute:'2-digit', second:'2-digit', hourCycle:'h23'
  });
  let runId, started, duration, calls, measured, input, output, peak, capacity, finished;

  function displayTime(value) {
    const date = new Date(value);
    if (!value || !Number.isFinite(date.getTime())) {
      time.textContent = '—';
      time.removeAttribute('datetime');
      time.title = 'به وقت تهران';
      return;
    }
    time.dateTime = date.toISOString();
    time.textContent = clock.format(date);
    time.title = date.toLocaleDateString('fa-IR', {timeZone:'Asia/Tehran', dateStyle:'full'}) + ' · به وقت تهران';
  }
  function displayDuration(ms) {
    elapsed.textContent = !Number.isFinite(ms) || ms < 0 ? '—'
      : ms < 1000 ? number(Math.floor(ms)) + ' میلی‌ثانیه' : number(ms / 1000) + ' ثانیه';
  }
  function render() {
    const complete = calls === measured && (calls > 0 || finished);
    const ratio = complete && capacity && measured ? peak / capacity : null;
    $('v3-call-count').textContent = runId ? number(calls) : '—';
    $('v3-token-total').textContent = complete ? number(input + output) : '—';
    $('v3-token-details').textContent = complete ? 'ورودی ' + number(input) + ' · خروجی ' + number(output)
      : finished && calls ? 'گزارش مصرف توکن کامل نیست.' : '';
    $('v3-token-window').textContent = (complete && measured ? number(peak) : '—') + ' / ' + (capacity ? number(capacity) : '—');
    $('v3-token-percent').textContent = ratio === null ? '—' : number(100 * ratio) + '٪';
    meter.hidden = ratio === null;
    meter.value = ratio ?? 0;
  }
  function start(id) {
    if (id !== runId) duration = null;
    runId = id;
    calls = measured = input = output = peak = 0;
    capacity = started = null;
    $('v3-run-catalog').hidden = true;
    finished = false;
    render();
  }
  function reset(selected = null) {
    start(null);
    $('v3-summary-label').textContent = selected ? 'پیام انتخابی' : 'آخرین پیام';
    displayTime(selected?.created_at);
    runId = selected?.run_id;
    duration = selected?.response_duration_ms;
    displayDuration(duration);
  }
  function messages(items) {
    const last = items.at(-1);
    if (last?.run_id !== runId) reset();
    displayTime(last?.created_at);
    runId = last?.run_id;
    const request = items.find(item => item.run_id === runId && item.role === 'user');
    if (Number.isFinite(request?.response_duration_ms)) {
      duration = request.response_duration_ms;
      displayDuration(duration);
    }
  }
  function event(item) {
    if (item.run_id !== runId) return;
    const p = item.payload || {};
    const narration = item.type === 'NARRATION_COMPLETED' && p.status !== 'SKIPPED';
    if (item.type === 'RUN_QUEUED') {
      started = Date.parse(item.timestamp);
      return;
    }
    if (item.type === 'INFERENCE_STARTED' && p.tool_catalog_mode && (p.iteration ?? 1) === 1) {
      const labels = {hybrid:'Hybrid', full:'Full', full_catalog:'Full Catalog',
        on_demand_retrieval:'On-demand', pre_retrieval:'Pre-retrieval'};
      $('v3-run-catalog-mode').textContent = labels[p.tool_catalog_mode] ?? p.tool_catalog_mode;
      $('v3-run-catalog').hidden = false;
    }
    if (item.type === 'INFERENCE_STARTED' || narration) {
      calls++;
      if (Number.isSafeInteger(p.context_limit_tokens) && p.context_limit_tokens > 0) capacity = p.context_limit_tokens;
      // In m08-context-v1 the recorded budget setting is exactly num_ctx
      // minus max_output_tokens. Recover the configured limit only. Never
      // use measured context_bytes to estimate actual token consumption.
      if (!capacity && p.context_profile_version === 'm08-context-v1' &&
          p.context_budget_unit === 'UTF8_BYTES_PROXY' &&
          Number.isSafeInteger(p.context_budget_bytes_proxy) && p.context_budget_bytes_proxy > 0 &&
          Number.isSafeInteger(p.output_reserved_tokens) && p.output_reserved_tokens > 0) {
        capacity = p.context_budget_bytes_proxy + p.output_reserved_tokens;
      }
    } else if (item.type === 'LLM_INPUT_CAPTURED') {
      // Older Ollama runs may include the exact window only in opt-in capture.
      const limit = p.capture?.request?.options?.num_ctx;
      if (!capacity && Number.isSafeInteger(limit) && limit > 0) capacity = limit;
    } else if (['RUN_COMPLETED','RUN_FAILED','RUN_CANCELLED'].includes(item.type)) {
      finished = true;
      if (duration == null && Number.isFinite(started)) displayDuration(Date.parse(item.timestamp) - started);
    } else if (item.type !== 'INFERENCE_COMPLETED') return;
    if (item.type === 'INFERENCE_COMPLETED' || narration) {
      const {input_tokens: sent, output_tokens: received} = p;
      // Older providers used a pair of zeroes when usage was unavailable.
      if (Number.isSafeInteger(sent) && sent >= 0 && Number.isSafeInteger(received) && received >= 0 && sent + received > 0) {
        measured++;
        input += sent;
        output += received;
        peak = Math.max(peak, sent + received);
      }
    }
    render();
  }
  reset();
  return {reset, start, messages, event, displayTime, displayDuration};
})();

async function api(path, options={}) {
  const response=await fetch('/api/v3'+path,{cache:'no-store',credentials:'same-origin',...options});
  if (response.status === 401 && omidBank && sessionReady) leaveWorkspace();
  if (!response.ok) { const error=new Error('Request failed'); error.status=response.status; if(response.status===409){try{const body=await response.json();if(typeof body.detail==='string')error.code=body.detail;}catch{}} throw error; }
  return response.json();
}
function json(method,body) { return {method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}; }
// Collapse history on narrow screens. Inspector access remains available in each view.
const sidebar = $('v3-sidebar'), inspector = $('v3-inspector');
const compact = matchMedia('(max-width: 959px)'), overlayTools = matchMedia('(max-width: 1279px)');
const scrim = document.querySelector('.scrim');
const search = $('v3-search');
const dashboard = createDashboard({formatDate: jalaliDate, refresh: () => loadOverview(true)});
let overviewRequest;

function resetOverview() {
  overviewRequest?.abort();
  overviewRequest = null;
  dashboard.reset();
}

async function createFromHome() {
  active = await api('/conversations', json('POST', {}));
  conversations.unshift(active);
  rememberChat(active.conversation_id);
  titleInput.value = $('chat-heading').textContent = active.title;
  rename.hidden = false;
  renderList();
}

async function loadOverview(requested = false) {
  resetOverview();
  if (!sessionReady || !bankingReady || $('v3-empty').hidden) return;
  // Read only within an existing, session-owned conversation. A first-time
  // visitor explicitly opts in before creating a scope for the overview.
  if (!conversations.length && !active) {
    if (!requested || busy) {
      dashboard.notice('برای دیدن موجودی و گردش حساب، یک گفت‌وگو بسازید.', 'ساخت گفت‌وگو و نمایش حساب‌ها');
      return;
    }
    busy = true;
    setControls();
    try {
      await createFromHome();
    } catch (error) {
      showError(error, feedbackNode);
      if (sessionReady) dashboard.notice('گفت‌وگو ساخته نشد.', 'تلاش دوباره');
      return;
    } finally {
      busy = false;
      setControls();
    }
  }
  const id = (active || conversations[0]).conversation_id;
  const controller = new AbortController();
  overviewRequest = controller;
  dashboard.notice('در حال دریافت اطلاعات حساب‌ها…');
  try {
    const snapshot = await api('/conversations/' + encodeURIComponent(id) + '/mock-banking',
                               {signal: controller.signal});
    if (controller !== overviewRequest) return;
    dashboard.render(snapshot, financialReady);
    setControls();
  } catch (error) {
    if (controller !== overviewRequest) return;
    if (error.status === 401) showError(error);
    else dashboard.notice('اطلاعات حساب‌ها در دسترس نیست.', 'تلاش دوباره');
  }
}
function showPanels(historyOpen, toolsOpen) {
  sidebar.hidden = !historyOpen;
  inspector.hidden = !toolsOpen;
  $('v3-menu').hidden = historyOpen;
  $('v3-home').hidden = historyOpen;
  $('v3-inspect').setAttribute('aria-expanded', String(toolsOpen));
  scrim.hidden = !(compact.matches && historyOpen || overlayTools.matches && toolsOpen);
  document.querySelector('.conversation').inert = !scrim.hidden;
  sidebar.inert = toolsOpen && overlayTools.matches;
}
function closePanels() {
  showPanels(!compact.matches && !sidebar.hidden, false);
}
function showInspector() {
  showPanels(!compact.matches && !sidebar.hidden, true);
  $('v3-inspector-close').focus();
}
$('v3-menu').addEventListener('click', () => {
  showPanels(true, !inspector.hidden && !overlayTools.matches);
  $('v3-collapse').focus();
});
$('v3-collapse').addEventListener('click', () => {
  showPanels(false, !inspector.hidden);
  $('v3-menu').focus();
});
$('v3-inspect').addEventListener('click', () => inspector.hidden ? showInspector() : closePanels());
$('v3-inspector-close').addEventListener('click', () => {
  closePanels();
  $('v3-inspect').focus();
});
scrim.addEventListener('click', closePanels);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !document.querySelector('dialog[open]')) closePanels();
});
compact.addEventListener('change', () => showPanels(!compact.matches, false));
overlayTools.addEventListener('change', closePanels);
showPanels(!compact.matches, false);

function applyTheme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  for (const toggle of [$('v3-theme'), $('v3-profile-theme')]) {
    toggle.title = dark ? 'حالت روشن' : 'حالت تیره';
    toggle.setAttribute('aria-label', toggle.title);
    toggle.querySelector('use').setAttribute('href', '/static/v3/omid/icons.svg#' + (dark ? 'sun' : 'moon'));
  }
}
let savedTheme;
try { savedTheme = localStorage.getItem('niusha-theme'); } catch {}
applyTheme(savedTheme ? savedTheme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches);
$('v3-profile-theme').addEventListener('click', toggleTheme);
$('v3-theme').addEventListener('click', toggleTheme);
function toggleTheme() {
  applyTheme(document.documentElement.dataset.theme !== 'dark');
  try { localStorage.setItem('niusha-theme', document.documentElement.dataset.theme); } catch {}
  workspacePages?.sync();
}
$('v3-date').textContent = new Date().toLocaleDateString('fa-IR-u-ca-persian', {dateStyle:'full'});

function historyGroup(stamp) {
  const today = new Date(), date = new Date(stamp);
  const day = d => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const age = (day(today) - day(date)) / 86400000;
  if (age <= 0) return 'امروز';
  if (age === 1) return 'دیروز';
  return age < 7 ? '۷ روز گذشته' : age < 30 ? '۳۰ روز گذشته' : 'قدیمی‌تر';
}

let workspacePages;

function setControls() {
  $('v3-agent-settings').hidden = !agentReady || !sessionReady || !storageReady;
  workspacePages?.sync();
  newChat.disabled=!storageReady||!sessionReady||busy;
  saveTitle.disabled=!storageReady||!sessionReady||busy||!active;
  deleteChat.disabled=!storageReady||!sessionReady||busy||!active||runPending;
  saveTitle.disabled=saveTitle.disabled||runPending;
  const onHome = !$('v3-empty').hidden;
  composer.disabled=!agentReady||!storageReady||!sessionReady||busy||(!active&&!onHome)||runPending;
  $('v3-home').disabled = newChat.disabled;
  $('v3-quick-transfer').hidden = !financialReady;
  $('v3-quick-payments').hidden = financialReady;
  $('v3-load-accounts').disabled = $('v3-refresh-balance').disabled = newChat.disabled;
  $('v3-profile').disabled = busy || runPending || exporting || semanticBusy;
  $('v3-logout').hidden = !omidBank || !sessionReady;
  $('v3-logout').disabled = $('v3-profile').disabled;
  $('v3-recover-chat').hidden = !active || onHome;
  $('v3-cancel-run').hidden = !runPending;
  send.hidden = runPending;
  for (const button of document.querySelectorAll('[data-prompt]')) {
    button.disabled = composer.disabled || !bankingReady;
  }
  for(const button of document.querySelectorAll('[data-workflow]')){
    button.disabled = !financialReady || composer.disabled || !bankingReady ||
      (button.hasAttribute('data-selected-account') && !dashboard.sourceAccount());
  }
  const presence = $('v3-presence');
  const ready = sessionReady && agentReady && navigator.onLine;
  presence.classList.toggle('ready', ready);
  presence.textContent = !navigator.onLine ? 'آفلاین' : runPending ? 'در حال پردازش…'
    : ready ? 'آنلاین' : busy ? 'در حال اتصال…' : 'در دسترس نیست';
  send.disabled=composer.disabled||!composer.value.trim();
  for(const button of chatList.querySelectorAll('button'))button.disabled=busy;
  for(const button of messageList.querySelectorAll('.inspect-run-button'))button.disabled=busy||runPending;
  if(interactionExpiryTimer!==null){clearTimeout(interactionExpiryTimer);interactionExpiryTimer=null;}
  let nextExpiry=Infinity;
  for(const fieldset of messageList.querySelectorAll('.interaction-fields')){
    const expiry=Date.parse(fieldset.dataset.expiresAt),expired=expiry<=Date.now();
    if(!expired&&pendingInteractions.has(fieldset.dataset.interactionId))nextExpiry=Math.min(nextExpiry,expiry);
    fieldset.disabled=!interactionReady||!active||busy||runPending||!pendingInteractions.has(fieldset.dataset.interactionId)||expired;
    const status=fieldset.parentElement.querySelector('.interaction-status');
    if(status)status.textContent=expired?'زمان این تعامل گذشته است.':!pendingInteractions.has(fieldset.dataset.interactionId)?'این تعامل دیگر فعال نیست.':fieldset.dataset.analysisChoice==='true'?'':'فقط ورودی آزمایشی؛ بدون اجرای مالی.';
  }
  if(Number.isFinite(nextExpiry))interactionExpiryTimer=setTimeout(setControls,Math.min(2147483647,Math.max(50,nextExpiry-Date.now()+20)));
  if(!financialReady)financialPanel.hidden=true;
  const finDisabled=!financialReady||!active||!sessionReady||busy||runPending;
  for(const node of financialPanel.querySelectorAll('button,input,select,textarea'))node.disabled=finDisabled||node.dataset.finLocked==='true';
  for(const node of messageList.querySelectorAll('.financial-open,.financial-resume-action'))node.disabled=finDisabled;
  mockRefresh.disabled=!bankingReady||!active||!sessionReady;
  memoryPanel.hidden=!memoryReady;memoryRefresh.disabled=!memoryReady||!active||!sessionReady;
  semanticLab.hidden=!semanticReady;
  const semanticDisabled=!semanticReady||!active||!sessionReady||busy||semanticBusy;
  $('v3-semantic-query').disabled=semanticDisabled;
  $('v3-semantic-catalog').disabled=semanticDisabled;
  $('v3-semantic-next').disabled=semanticDisabled||!semanticPage;
  $('v3-compute-run').disabled=semanticDisabled||!computationReady;
  $('v3-compute-example').disabled=semanticDisabled||!computationReady;
  semanticInput.disabled=!semanticReady||!active||!sessionReady;
  moreChats.hidden=!nextCursor;
  moreChats.disabled=!storageReady||busy;
  $('v3-export-run').disabled=exporting||busy||runPending||!sessionReady||!active||inspectedRun?.chatId!==active.conversation_id;
  $('v3-export-conversation').disabled=exporting||busy||runPending||!sessionReady||!active||!agentReady;
  $('v3-export-history').disabled=exporting||busy||runPending||!sessionReady||!active;
  $('v3-cancel-run').disabled=busy||!sessionReady||!agentReady||!active||!runPending||!activeRunRef;
  $('v3-recover-chat').disabled=busy||!sessionReady||!active;
  $('v3-mock-reset').hidden=omidBank; $('v3-mock-reset').disabled=omidBank||busy||runPending||!sessionReady||!active||!financialReady;
  $('v3-evaluate-run').disabled=exporting||busy||runPending||!sessionReady||!active||inspectedRun?.chatId!==active.conversation_id;
}
function closeWatch(){if(watcher){watcher.close();watcher=null;}}
function resetSemantic(){
  semanticSerial++;semanticBusy=false;semanticPage=null;
  semanticStatus.textContent='Select a query.';semanticJSON.textContent='No query selected.';
}
function clearSelection(keepList=false){
  workspacePages?.close(true);
  runSummary.reset();
  resetOverview();
  if (!keepList) {
    profileName = null;
    $('v3-profile').removeAttribute('data-initial');
    $('v3-welcome').textContent='سلام، از کجا شروع کنیم؟';
    $('v3-profile').hidden = true;
    $('v3-profile').textContent = '';
    $('v3-profile-users').replaceChildren();
  }
  stopWait();
  resetMemory();resetSemantic();resetFinancial();
  closeWatch();runPending=false;activeRunRef=null;rememberChat(null);resetEvaluation();inspectedRun=null;$('v3-trace-feedback').textContent='';pendingDraft=null;composer.value='';runEvents.replaceChildren();runStatus.textContent='No run selected.';graph.reset();
  mockData.replaceChildren();mockStatus.textContent='Select a conversation to view mock data.';
  generation++;listGeneration++;active=null;pendingInteractions.clear();olderCursor=null;
  if(!keepList) { conversations=[];nextCursor=null; }
  search.value=''; titleInput.value=''; rename.open=false; chatStatus.textContent='';
  rename.hidden=true;messageList.replaceChildren();older.hidden=true;
  $('v3-empty').scrollTop = 0;
  $('chat-heading').textContent='دستیار امید'; $('v3-history').hidden=true; $('v3-empty').hidden=false;
  renderList();
}
function showError(error, target=historyStatus) {
  target.textContent=error.status===401?'نشست منقضی شده است. صفحه را تازه کنید.':error.status===409?'وضعیت گفت‌وگو تغییر کرد. دوباره آن را باز کنید.':error.status===503?'اتصال به سرویس برقرار نشد. دوباره تلاش کنید.':error.status===422?'متن نامعتبر یا حساس است. فقط داده آزمایشی وارد کنید.':'درخواست انجام نشد. دوباره تلاش کنید.';
  if(error.status===401){sessionReady=false;clearSelection();historyStatus.textContent=feedbackNode.textContent='نشست منقضی شده است. صفحه را تازه کنید.';setControls();}
}
// Persian display only. Typed API dates stay Gregorian ISO; raw debug exports remain unchanged.
function jalaliDate(value){
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return value;
  const d=new Date(value+'T00:00:00Z');if(!Number.isFinite(d.getTime())||d.toISOString().slice(0,10)!==value)return value;
  return new Intl.DateTimeFormat('fa-IR-u-ca-persian',{year:'numeric',month:'2-digit',day:'2-digit',timeZone:'UTC'}).format(d);
}
function isoFromJalali(value){
  const normalized=value.trim().replace(/[۰-۹٠-٩]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.includes(c)?'۰۱۲۳۴۵۶۷۸۹'.indexOf(c):'٠١٢٣٤٥٦٧٨٩'.indexOf(c)));
  const match=/^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/.exec(normalized);if(!match)return null;
  const [,y,m,d]=match,target=Number(y)*10000+Number(m)*100+Number(d);
  if(+m<1||+m>12||+d<1||+d>31)return null;
  const fmt=new Intl.DateTimeFormat('en-US-u-ca-persian',{year:'numeric',month:'numeric',day:'numeric',timeZone:'UTC'});
  let lo=Date.UTC(1900,0,1)/86400000,hi=Date.UTC(2100,11,31)/86400000;
  while(lo<=hi){const mid=Math.floor((lo+hi)/2),date=new Date(mid*86400000),p=Object.fromEntries(fmt.formatToParts(date).map(x=>[x.type,x.value]));const v=Number(p.year)*10000+Number(p.month)*100+Number(p.day);if(v===target)return date.toISOString().slice(0,10);if(v<target)lo=mid+1;else hi=mid-1;}
  return null;
}
function displayDates(value){
  return typeof value==='string'?value.replace(/\b(?:19|20|21)\d{2}-\d{2}-\d{2}\b/g,jalaliDate).replaceAll('میلادی','شمسی'):value;
}
// Display policy only: exact decimal shift, no Number rounding and no mutation
// of evidence, filters, transfer input units, or persisted response snapshots.
function displayRial(value){
  if(typeof value!=='string')return value;
  return value.replace(/(-?[0-9۰-۹٠-٩][0-9۰-۹٠-٩,٬]*(?:[.٫][0-9۰-۹٠-٩]+)?)\s+تومان/g,(_,raw)=>{
    const ascii=raw.replace(/[۰-۹٠-٩]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.includes(c)?'۰۱۲۳۴۵۶۷۸۹'.indexOf(c):'٠١٢٣٤٥٦٧٨٩'.indexOf(c))).replace(/[,٬]/g,'').replace('٫','.');
    if(!/^-?\d+(?:\.\d+)?$/.test(ascii))return _;
    const negative=ascii.startsWith('-'),[whole,fraction='']=ascii.replace(/^-/,'').split('.');
    const digits=(whole+(fraction||'0')).replace(/^0+(?=\d)/,'');
    const places=Math.max(0,fraction.length-1),padded=digits.padStart(places+1,'0');
    const main=places?padded.slice(0,-places):padded;
    const tail=places?padded.slice(-places).replace(/0+$/,''):'';
    const grouped=main.replace(/\B(?=(\d{3})+(?!\d))/g,'٬');
    return ((negative?'-':'')+grouped+(tail?'٫'+tail:'')).replace(/\d/g,d=>'۰۱۲۳۴۵۶۷۸۹'[Number(d)])+' ریال';
  }).replace(/\(تومان\)/g,'(ریال)');
}
function displayCollection(headers,rows){
  // Historical snapshots may contain both unit columns. Only collapse a pair
  // when the headers and every verified, explicitly unit-tagged value agree.
  const drop=new Set();
  for(let j=0;j<headers.length;j++)for(let i=0;i<j;i++){
    if(headers[i]!==headers[j]||drop.has(i)||drop.has(j))continue;
    if(rows.every(r=>typeof r[i]==='string'&&typeof r[j]==='string'&&
       ((r[i].endsWith(' ریال')&&r[j].endsWith(' تومان'))||(r[j].endsWith(' ریال')&&r[i].endsWith(' تومان')))&&displayRial(r[i])===displayRial(r[j])))drop.add(j);
  }
  return {headers:headers.filter((_,i)=>!drop.has(i)),rows:rows.map(r=>r.filter((_,i)=>!drop.has(i)))};
}
function renderList() {
  chatList.replaceChildren();
  const query = search.value.trim().toLocaleLowerCase('fa');
  let previous;
  for (const chat of conversations) {
    if (!chat.title.toLocaleLowerCase('fa').includes(query)) continue;
    const group = historyGroup(chat.updated_at);
    if (group !== previous) {
      const heading = document.createElement('h3');
      heading.className = 'chat-group';
      heading.textContent = group;
      chatList.append(heading);
      previous = group;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-current', String(active?.conversation_id === chat.conversation_id));
    const updated = new Date(chat.updated_at);
    button.title = chat.title + ' · ' + updated.toLocaleString('fa-IR-u-ca-persian');
    const label = document.createElement('bdi'), stamp = document.createElement('time');
    label.textContent = chat.title;
    stamp.dateTime = chat.updated_at;
    stamp.textContent = updated.toLocaleString('fa-IR-u-ca-persian',
      {month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit'});
    button.append(label,stamp);
    button.addEventListener('click', () => {
      if (busy || workspacePages?.close() === false) return;
      if (compact.matches) closePanels();
      void openChat(chat.conversation_id);
    });
    chatList.append(button);
  }
  historyStatus.textContent = previous ? '' : query ? 'در فهرست فعلی چیزی پیدا نشد.' : 'هنوز گفت‌وگویی ندارید.';
  setControls();
}
search.addEventListener('input', renderList);
async function loadChats(append=false) {
  const current=++listGeneration;
  const cursor=append?nextCursor:null;
  const data=await api('/conversations?limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''));
  if(current!==listGeneration) return;
  conversations=append?[...conversations,...data.items.filter(item=>!conversations.some(x=>x.conversation_id===item.conversation_id))]:data.items;
  nextCursor=data.next_cursor; renderList();
}
// Render the backend's bounded pipe-table presentation as DOM text nodes only.
// Arbitrary Markdown/HTML remains plain text; never interpret it as markup.
function renderAssistantContent(el, content){
  const lines=displayDates(content).replace(/\*\*([^*\n]+)\*\*/g,'$1').replaceAll('**','').split('\n');
  const cells=line=>{const t=line.trim();return t.startsWith('|')&&t.endsWith('|')?t.slice(1,-1).split('|').map(v=>v.trim()):null;};
  let i=0, plain=[];
  const flush=()=>{if(plain.length){el.append(document.createTextNode(plain.join('\n')+'\n'));plain=[];}};
  while(i<lines.length){
    const head=cells(lines[i]),rule=i+1<lines.length?cells(lines[i+1]):null;
    if(head&&head.length<=6&&head.every(Boolean)&&rule&&rule.length===head.length&&rule.every(v=>v==='---')){
      const rows=[];let end=i+2;
      while(end<lines.length&&rows.length<100){const row=cells(lines[end]);if(!row||row.length!==head.length)break;rows.push(row);end++;}
      if(rows.length){
        flush();const wrap=document.createElement('div'),table=document.createElement('table');wrap.className='response-table-wrap';table.className='response-table';
        const thead=document.createElement('thead'),tbody=document.createElement('tbody');
        const rowNode=(values,header)=>{const tr=document.createElement('tr');for(const value of values){const td=document.createElement(header?'th':'td');if(header)td.scope='col';td.textContent=displayRial(value);tr.append(td);}return tr;};
        const presentation=displayCollection(head,rows);thead.append(rowNode(['ردیف',...presentation.headers],true));for(const [i,row] of presentation.rows.entries())tbody.append(rowNode([(i+1).toLocaleString('fa-IR'),...row],false));table.append(thead,tbody);wrap.append(table);el.append(wrap);i=end;continue;
      }
    }
    plain.push(lines[i++]);
  }
  if(plain.length)el.append(document.createTextNode(plain.join('\n')));
}
// M10: every action is a fixed, same-origin typed event. Never execute a
// component callback or read endpoint/handler/financial authority from the model.
function renderInteraction(b, response){
  const kinds=['single_select','multi_select','action_buttons','form','text_input','amount_input','date_input','date_range_input'];
  const identifier=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(v);
  if(!identifier(b.interaction_id)||!Array.isArray(response.interaction_refs)||response.interaction_refs.length!==1||response.interaction_refs[0]!==b.interaction_id||
     !Number.isSafeInteger(b.revision)||b.revision<0||!kinds.includes(b.kind)||!['collect','agent'].includes(b.continuation)||typeof b.prompt!=='string'||
     typeof b.expires_at!=='string'||!Number.isFinite(Date.parse(b.expires_at))||!Array.isArray(b.options)||!Array.isArray(b.fields)||b.options.length>12||b.fields.length>6)throw new Error('Invalid interaction');
  const selection=['single_select','multi_select','action_buttons'].includes(b.kind);
  if(selection?(!b.options.length||b.fields.length):(!b.fields.length||b.options.length))throw new Error('Invalid interaction shape');
  if(!selection&&b.kind!=='form'&&(b.fields.length!==1||b.fields[0].kind+'_input'!==b.kind))throw new Error('Invalid input shape');
  const draftValues=b.draft_values??{};
  if(!draftValues||typeof draftValues!=='object'||Array.isArray(draftValues)||Object.keys(draftValues).some(k=>!b.fields.some(f=>f.field_id===k)))throw new Error('Invalid draft');
  const ids=new Set([b.interaction_id]);
  const validateId=id=>{if(!identifier(id)||ids.has(id))throw new Error('Duplicate interaction ID');ids.add(id);};
  const wrap=document.createElement('section');wrap.className='response-interaction'+(b.analysis_request?' analytical-account-choice':'');
  const form=document.createElement('form'),fieldset=document.createElement('fieldset'),legend=document.createElement('legend');
  legend.textContent=b.prompt;fieldset.className='interaction-fields';fieldset.dataset.interactionId=b.interaction_id;fieldset.dataset.expiresAt=b.expires_at;fieldset.dataset.analysisChoice=b.analysis_request?'true':'false';
  fieldset.disabled=true;fieldset.append(legend);form.append(fieldset);
  const status=document.createElement('small');status.className='interaction-status';status.textContent='در انتظار بررسی وضعیت تعامل…';
  const error=document.createElement('div');error.className='interaction-error';error.setAttribute('role','status');
  const actionRow=document.createElement('div');actionRow.className='interaction-actions';
  const choices=[],inputs=[];let draft=null;
  const submit=async(action,selected=[],values={},clear_fields=[])=>{
    if(fieldset.disabled||!active||busy||runPending||Date.parse(b.expires_at)<=Date.now())return;
    const event={action,selected,values,clear_fields,revision:b.revision};const key=JSON.stringify(event);
    if(!draft||draft.key!==key)draft={key,id:clientId()};
    error.textContent='';
    try{await submitInteraction(b,{...event,client_event_id:draft.id});}
    catch(e){error.textContent=e.status===422?'ورودی معتبر نیست؛ نوع، مقدار و فیلدهای ضروری را بررسی کنید.':e.status===409?'این تعامل تغییر کرده یا دیگر فعال نیست.':'ثبت ورودی ناموفق بود؛ دوباره تلاش کنید.';}
  };
  if(selection){
    for(const option of b.options){
      if(!option||typeof option.label!=='string')throw new Error('Invalid option');validateId(option.option_id);
      if(b.kind==='action_buttons'){
        const button=document.createElement('button');button.type='button';button.textContent=option.label;button.addEventListener('click',()=>void submit('submit',[option.option_id]));fieldset.append(button);
      }else{
        const label=document.createElement('label'),input=document.createElement('input');label.className='interaction-option';
        input.type=b.kind==='multi_select'?'checkbox':'radio';input.name=b.interaction_id;input.value=option.option_id;input.required=b.kind==='single_select';
        label.append(input,document.createTextNode(option.label));fieldset.append(label);choices.push(input);
      }
    }
  }else{
    for(const field of b.fields){
      if(!field||typeof field.label!=='string'||typeof field.required!=='boolean'||!['text','amount','date','date_range'].includes(field.kind)||
        (field.kind==='amount'?!['IRR','TOMAN'].includes(field.unit):field.unit!==null))throw new Error('Invalid field');validateId(field.field_id);
      const label=document.createElement('label');label.className='interaction-input-label';label.textContent=field.label+(['date','date_range'].includes(field.kind)?' (شمسی)':'')+(field.kind==='amount'?' ('+(field.unit==='IRR'?'ریال':'تومان')+')':'')+(field.required?' *':'');
      const makeInput=(type)=>{const input=document.createElement('input');input.type=type==='date'?'text':type;input.required=field.required;if(type==='date'){input.dataset.calendar='persian';input.placeholder='۱۴۰۵/۰۹/۱۸';input.dir='ltr';input.maxLength=10;input.inputMode='text';}else if(type==='number'){input.min='1';input.max='1000000000000';input.step='1';input.inputMode='numeric';}else input.maxLength=480;return input;};
      const input=makeInput(field.kind==='amount'?'number':field.kind==='text'?'text':'date');
      if(field.kind==='date_range'){
        const start=document.createElement('label'),end=document.createElement('label'),second=makeInput('date');start.textContent='از';end.textContent='تا';start.append(input);end.append(second);const pair=document.createElement('div');pair.className='interaction-date-range';pair.append(start,end);fieldset.append(label,pair);
        if(Object.hasOwn(draftValues,field.field_id)){const v=draftValues[field.field_id];if(!v||typeof v.start!=='string'||typeof v.end!=='string')throw new Error('Invalid date range draft');input.value=jalaliDate(v.start);second.value=jalaliDate(v.end);}
        inputs.push({field,input,second});
      }else{
        if(Object.hasOwn(draftValues,field.field_id)){const v=draftValues[field.field_id];if(field.kind==='amount'?!Number.isSafeInteger(v):typeof v!=='string')throw new Error('Invalid draft value');input.value=field.kind==='date'?jalaliDate(v):String(v);}
        label.append(input);fieldset.append(label);inputs.push({field,input});
      }
    }
  }
  const gather=(action)=>{
    if(fieldset.disabled||(action==='submit'&&!form.reportValidity()))return;
    const selected=choices.filter(c=>c.checked).map(c=>c.value),values={},clearFields=[];
    if(selection&&!selected.length){error.textContent='حداقل یک گزینه انتخاب کنید.';return;}
    for(const {field,input,second} of inputs){
      if(!input.value&&!second?.value){if(Object.hasOwn(draftValues,field.field_id))clearFields.push(field.field_id);continue;}
      if(field.kind==='date_range'){
        const from=isoFromJalali(input.value),to=isoFromJalali(second.value);if(!from||!to||from>to){error.textContent='بازه تاریخ شمسی معتبر نیست.';return;}values[field.field_id]={start:from,end:to};
      }else if(field.kind==='amount'){
        const amount=Number(input.value);if(!Number.isSafeInteger(amount)||amount<1||amount>1000000000000){error.textContent='مبلغ صحیح و معتبر وارد کنید.';return;}values[field.field_id]=amount;
      }else if(field.kind==='date'){const iso=isoFromJalali(input.value);if(!iso){error.textContent='تاریخ شمسی معتبر نیست.';return;}values[field.field_id]=iso;}else values[field.field_id]=input.value;
    }
    if(!selected.length&&!Object.keys(values).length&&!clearFields.length){error.textContent='حداقل یک مقدار وارد کنید.';return;}
    void submit(action,selected,values,clearFields);
  };
  if(b.kind!=='action_buttons'){
    const send=document.createElement('button');send.type='submit';send.textContent=b.continuation==='agent'?'ثبت و ادامه':'ثبت ورودی';actionRow.append(send);
  }
  if(!selection&&b.revision<24){const save=document.createElement('button');save.type='button';save.textContent='ذخیره پیش‌نویس';save.addEventListener('click',()=>gather('revise'));actionRow.append(save);}
  if(!b.analysis_request){const cancel=document.createElement('button');cancel.type='button';cancel.textContent='لغو';cancel.addEventListener('click',()=>void submit('cancel'));actionRow.append(cancel);fieldset.append(actionRow);}
  form.addEventListener('submit',event=>{event.preventDefault();gather('submit');});
  wrap.append(form,status,error);return wrap;
}

async function submitInteraction(block,event){
  if(!active||busy||runPending||!pendingInteractions.has(block.interaction_id))return;
  const chat=active;busy=true;setControls();
  try{
    const path='/conversations/'+encodeURIComponent(chat.conversation_id)+'/interactions/'+encodeURIComponent(block.interaction_id)+'/events';
    const run=await api(path,json('POST',{...event,expected_version:chat.state_version}));
    await openChat(chat.conversation_id);
    if(!watcher&&active?.conversation_id===chat.conversation_id)watchRun(chat.conversation_id,run.run_id,runPending);
    await loadChats();
  }catch(e){
    if(e.status===409){await openChat(chat.conversation_id);chatStatus.textContent='تعامل دیگر فعال نیست یا وضعیت مکالمه تغییر کرده است.';}
    else showError(e,chatStatus);
    throw e;
  }finally{busy=false;setControls();}
}

// Only explicit user interaction fetches current synthetic card display fields.
// The response snapshot contains aliases, never payment credentials.
function renderMockCardDetails(aliases){
  if(!Array.isArray(aliases)||!aliases.length||aliases.length>100||aliases.some(a=>typeof a!=='string'||!a||a.length>160))throw new Error('Invalid card details');
  const section=document.createElement('section');section.className='response-mock-card-details';
  const controls=document.createElement('div');controls.className='mock-card-choices';
  const detail=document.createElement('div');detail.className='mock-card-detail';
  const id=active?.conversation_id, current=generation;let sequence=0;
  for(const alias of aliases){
    const btn=document.createElement('button');btn.type='button';btn.textContent=aliases.length===1?'نمایش جزئیات آزمایشی '+alias:alias;
    btn.addEventListener('click',async()=>{
      const attempt=++sequence;detail.textContent='در حال دریافت اطلاعات آزمایشی…';
      try{
        if(!id||current!==generation||active?.conversation_id!==id)throw new Error('Expired view');
        const data=await api('/conversations/'+encodeURIComponent(id)+'/mock-banking/card-details?alias='+encodeURIComponent(alias));
        if(attempt!==sequence||current!==generation||active?.conversation_id!==id)return;
        if(data.synthetic!==true||data.alias!==alias)throw new Error('Invalid mock card');
        const fields=data.provider==='omidbank'?[['نام کارت','alias'],['حساب متصل','account_alias'],['شماره کارت','card_number'],['انقضا','expiry'],['وضعیت','status']]:[['نام کارت','alias'],['حساب متصل','account_alias'],['شماره کارت آزمایشی','card_number'],['شماره حساب آزمایشی','account_number'],['شبای آزمایشی','iban'],['CVV2 آزمایشی','cvv2'],['تاریخ انقضا (شمسی)','expiry'],['وضعیت','status']];
        const list=document.createElement('dl');
        for(const [label,key] of fields){if(typeof data[key]!=='string')throw new Error('Invalid mock field');const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=data[key];dd.dir=['alias','account_alias'].includes(key)?'auto':'ltr';list.append(dt,dd);}
        const note=document.createElement('small');note.textContent='فقط داده نمایشی MOCK؛ برای پرداخت واقعی معتبر نیست.';
        const hide=document.createElement('button');hide.type='button';hide.textContent='پنهان کردن جزئیات';hide.addEventListener('click',()=>{++sequence;detail.replaceChildren();});
        detail.replaceChildren(list,note,hide);
      }catch{if(attempt===sequence&&current===generation&&active?.conversation_id===id)detail.textContent='جزئیات کارت در دسترس نیست.';}
    });controls.append(btn);
  }
  section.append(controls,detail);return section;
}

// A chart's fallback table is redundant only when a nearby explicit table
// contains every plotted label/value pair under matching column headings.
// Keep matching local to the same chart section (never across period headings).
function chartHasExplicitTable(blocks,index){
  const chart=blocks[index];
  if(!Array.isArray(chart.points)||!chart.points.length)return false;
  const normalize=v=>typeof v==='string'?displayDates(displayRial(v)).trim().replace(/[۰-۹٠-٩]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.includes(c)?'۰۱۲۳۴۵۶۷۸۹'.indexOf(c):'٠١٢٣٤٥٦٧٨٩'.indexOf(c))).replace(/٬/g,','):null;
  const header=v=>normalize(v)?.replace(/\s*\(ریال\)\s*$/,'').trim();
  const x=header(chart.x_label),y=header(chart.y_label);
  for(const direction of [-1,1]){
    for(let i=index+direction;i>=0&&i<blocks.length;i+=direction){
      const b=blocks[i];if(!b||b.type!=='table')break;
      if(!Array.isArray(b.headers)||!Array.isArray(b.rows)||!b.rows.every(r=>Array.isArray(r)&&r.length===b.headers.length))continue;
      const xi=b.headers.findIndex(h=>header(h)===x||(x==='ماه'&&header(h)==='ماه / بازه'));
      const yi=b.headers.findIndex(h=>header(h)===y);
      if(xi<0||yi<0||xi===yi)continue;
      const remaining=b.rows.map(r=>JSON.stringify([normalize(r[xi]),normalize(r[yi])]));
      if(chart.points.every(p=>{const j=remaining.indexOf(JSON.stringify([normalize(p.label),normalize(p.value)]));if(j<0)return false;remaining.splice(j,1);return true;}))return true;
    }
  }
  return false;
}

// M09: render only versioned backend-owned informational snapshots. Never
// interpret model text, component values or labels as HTML, scripts or events.
function renderResponseSnapshot(el, response){
  if(!response||response.schema_version!==1||response.component_version!==1||!Array.isArray(response.blocks)||!response.blocks.length||response.blocks.length>256)return false;
  const frag=document.createDocumentFragment();
  const textNode=(tag,value,cls,convert=true)=>{if(typeof value!=='string')throw new Error('Invalid response text');const e=document.createElement(tag);if(cls)e.className=cls;e.textContent=displayDates(convert?displayRial(value):value);return e;};
  const table=(headers,rows)=>{
    if(!Array.isArray(headers)||!headers.length||headers.length>6||!Array.isArray(rows)||!rows.length||rows.length>100||!rows.every(r=>Array.isArray(r)&&r.length===headers.length))throw new Error('Invalid response collection');
    ({headers,rows}=displayCollection(headers,rows));
    const wrap=document.createElement('div'),t=document.createElement('table'),head=document.createElement('thead'),body=document.createElement('tbody');wrap.className='response-table-wrap';t.className='response-table';
    const row=(values,isHeader)=>{const tr=document.createElement('tr');for(const v of values){const td=textNode(isHeader?'th':'td',v);if(isHeader)td.scope='col';tr.append(td);}return tr;};
    head.append(row(['ردیف',...headers],true));for(const [i,r] of rows.entries())body.append(row([(i+1).toLocaleString('fa-IR'),...r],false));t.append(head,body);wrap.append(t);return wrap;
  };
  const svgNode=(tag,attrs={},value)=>{const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(value!==undefined)e.textContent=displayDates(displayRial(value));return e;};
  try{
    for(const [blockIndex,b] of response.blocks.entries()){
      if(!b||typeof b.type!=='string')throw new Error('Invalid response block');
      if(['text','heading','summary'].includes(b.type))frag.append(textNode(b.type==='heading'?'h3':'div',b.content.replace(/\*\*([^*\n]+)\*\*/g,'$1').replaceAll('**',''),'response-'+b.type,Boolean(response.binding_refs?.length)||response.origin==='BACKEND'||response.origin==='WORKFLOW'));
      else if(b.type==='divider')frag.append(document.createElement('hr'));
      else if(b.type==='interaction')frag.append(renderInteraction(b,response));
      else if(b.type==='card_details'){if(b.synthetic!==true)throw new Error('Invalid mock card details');frag.append(renderMockCardDetails(b.card_aliases));}
      else if(['operation_summary','receipt','execution_status'].includes(b.type)){
        if(b.synthetic!==true||typeof b.operation_id!=='string'||! /^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$/.test(b.operation_id)||!Number.isSafeInteger(b.revision)||b.revision<0)throw new Error('Invalid financial block');
        if((b.type==='receipt')!==(['SUCCEEDED','PARTIAL','FAILED_BATCH'].includes(b.status))||(b.type==='operation_summary')!==['WAITING_INPUT','AWAITING_CONFIRMATION'].includes(b.status))throw new Error('Invalid financial status');
        const box=document.createElement('section');box.className='response-financial';box.dataset.finOperation=b.operation_id;box.append(textNode('div',b.content,'financial-history-summary'));
        const btn=textNode('button',b.type==='operation_summary'?'ادامه عملیات':'مشاهده رسید','financial-open');btn.type='button';btn.addEventListener('click',()=>void openFinancialOperation(b.operation_id));box.append(btn);frag.append(box);
      }
      else if(b.type==='metric'||b.type==='progress'){
        const box=document.createElement('div');box.className='response-metric';box.append(textNode('div',b.label,'response-metric-label'),textNode('strong',b.value));
        if(b.type==='progress'){
          if(!Number.isInteger(b.basis_points)||b.basis_points<0||b.basis_points>10000)throw new Error('Invalid progress');
          const p=document.createElement('progress');p.max=10000;p.value=b.basis_points;p.setAttribute('aria-label',b.label);box.append(p);
        }
        frag.append(box);
      }else if(['table','list','key_value','collapsible'].includes(b.type)){
        // Validate the same rectangular collection even when its visual layout differs.
        const rendered=table(b.headers,b.rows);
        if(b.type==='table')frag.append(rendered);
        else if(b.type==='collapsible'){
          const details=document.createElement('details');details.className='response-details';details.open=true;details.append(textNode('summary','نمایش جزئیات'),rendered);frag.append(details);
        }else if(b.type==='key_value'){
          if(b.headers.length!==2)throw new Error('Invalid key/value');
          const dl=document.createElement('dl');dl.className='response-key-values';for(const r of b.rows)dl.append(textNode('dt',r[0]),textNode('dd',r[1]));frag.append(dl);
        }else{
          const ul=document.createElement('ol');ul.className='response-list';const shown=displayCollection(b.headers,b.rows);for(const [index,r] of shown.rows.entries())ul.append(textNode('li',(index+1).toLocaleString('fa-IR')+'. '+r.map((v,i)=>shown.headers[i]+': '+v).join('؛ ')));ul.style.listStyle='none';frag.append(ul);
        }
      }else if(b.type==='chart'){
        frag.append(renderComparisonChart(b,table,textNode,svgNode,chartHasExplicitTable(response.blocks,blockIndex)));
      }else throw new Error('Unsupported response block');
    }
  }catch(_){return false;}
  el.append(frag);return true;
}
function renderComparisonChart(b,table,textNode,svgNode,separateTable=false){
        if(!['bar','line'].includes(b.chart_type)||!Array.isArray(b.points)||!b.points.length||b.points.length>100)throw new Error('Invalid chart');
        const points=b.points,rows=points.map(p=>[p.label,p.value]);
        const nums=points.map(p=>{if(typeof p.number!=='string'||! /^-?(?:0|[1-9][0-9]{0,18})(?:\.[0-9]{1,6})?$/.test(p.number))throw new Error('Invalid chart number');const n=Number(p.number);if(!Number.isFinite(n))throw new Error('Invalid chart number');return n;});
        const figure=document.createElement('figure');figure.className='response-chart';figure.append(textNode('figcaption',b.y_label+' — '+b.x_label));
        // Numeric conversion is ONLY for geometry. All displayed values are exact
        // backend-formatted strings; no sums, ratios or currency conversion in JS.
        const w=Math.max(360,points.length*(points.length<=12?154:32)+48),h=208,lo=Math.min(0,...nums),hi=Math.max(0,...nums),range=hi-lo||1;
        const y=n=>32+(hi-n)/range*142,step=(w-48)/points.length,x=i=>24+step*(i+.5);
        const scroll=document.createElement('div');scroll.className='response-chart-scroll';
        const svg=svgNode('svg',{viewBox:`0 0 ${w} ${h}`,width:w,height:h,role:'img','aria-label':b.y_label});
        svg.append(svgNode('line',{x1:20,x2:w-14,y1:y(0),y2:y(0),stroke:'currentColor','stroke-opacity':'.35'}));
        if(b.chart_type==='line')svg.append(svgNode('polyline',{points:nums.map((n,i)=>`${x(i)},${y(n)}`).join(' '),fill:'none',stroke:'#168579','stroke-width':2}));
        nums.forEach((n,i)=>{
          const mark=b.chart_type==='bar'?svgNode('rect',{x:x(i)-Math.min(step*.28,32),y:Math.min(y(n),y(0)),width:Math.min(step*.56,64),height:Math.abs(y(n)-y(0)),fill:'#168579',rx:2}):svgNode('circle',{cx:x(i),cy:y(n),r:3,fill:'#168579'});
          mark.append(svgNode('title',{},points[i].label+' — '+points[i].value));svg.append(mark);
          if(b.chart_type==='bar'&&points.length<=12)svg.append(svgNode('text',{x:x(i),y:Math.max(13,Math.min(y(n),y(0))-8),'text-anchor':'middle','font-size':11,fill:'currentColor'},points[i].value));
          if(points.length<=12||i===0||i===nums.length-1||i%Math.max(1,Math.ceil(nums.length/6))===0)svg.append(svgNode('text',{x:x(i),y:195,'text-anchor':'middle','font-size':11,fill:'currentColor'},points[i].label.length>14?points[i].label.slice(0,13)+'…':points[i].label));
        });
        scroll.append(svg);figure.append(scroll);if(b.chart_type==='line')figure.append(textNode('small','محور افقی ترتیب رکوردها را نشان می‌دهد، نه فاصله زمانی.'));if(!separateTable)figure.append(table([b.x_label,b.y_label],rows));return figure;
}
let waitTimer=null, waitStarted=null, waitNode=null;
function stopWait(){
  if(waitTimer!==null)clearInterval(waitTimer);
  waitTimer=null;waitStarted=null;waitNode?.remove();waitNode=null;
}
function showWait(group,started){
  stopWait();waitStarted=Number.isFinite(started)?started:Date.now();
  waitNode=document.createElement('span');waitNode.className='message-wait-timer';group.append(waitNode);
  const tick=()=>{
    const ms=Math.max(0,Date.now()-waitStarted);
    runSummary.displayDuration(ms);
    const seconds=Math.floor(ms/1000);
    waitNode.textContent='زمان انتظار: '+Math.floor(seconds/60).toLocaleString('fa-IR')+':'+String(seconds%60).padStart(2,'0').replace(/[0-9]/g,d=>'۰۱۲۳۴۵۶۷۸۹'[Number(d)]);};
  tick();waitTimer=setInterval(tick,250);
}
function renderMessages(items,prepend=false,submitted=null){
  if (!prepend) runSummary.messages(items);
  const scroll=$('v3-history'),beforeHeight=scroll.scrollHeight,beforeTop=scroll.scrollTop;
  const nodes=items.map(item=>{
    const group=document.createElement('div'),el=document.createElement('article');el.className='history-message '+(item.role==='user'?'user':'assistant');if(item.role==='assistant'){if(!renderResponseSnapshot(el,item.response))renderAssistantContent(el,item.content);}else el.textContent=item.content;group.append(el);
    if(item.run_id&&item.role==='user'){
      const inspect=document.createElement('button');inspect.type='button';inspect.className='inspect-run-button';inspect.title='Inspect run';inspect.textContent='جزئیات اجرا';
      inspect.disabled=busy||runPending;
      inspect.addEventListener('click',()=>{
        if(!active||busy||runPending)return;
        showInspector();
        inspector.scrollTop=0;
        runSummary.reset(item);
        runEvents.replaceChildren();graph.reset();graph.changeTab('graph');
        watchRun(active.conversation_id,item.run_id,false);
      });
      group.append(inspect);
    }
    if(item.role==='user'&&Number.isFinite(item.response_duration_ms)&&item.response_duration_ms>=0){
      const duration=document.createElement('span');duration.className='message-wait-timer';
      const seconds=Math.floor(item.response_duration_ms/1000);duration.textContent='زمان پاسخ: '+Math.floor(seconds/60).toLocaleString('fa-IR')+':'+String(seconds%60).padStart(2,'0').replace(/[0-9]/g,d=>'۰۱۲۳۴۵۶۷۸۹'[Number(d)]);group.append(duration);
    }
    if(!prepend&&runPending&&item.role==='user'&&item.run_id===activeRunRef)showWait(group,submitted?.runId===item.run_id?submitted.started:Date.parse(item.created_at));
    return group;
  });
  if(prepend){messageList.prepend(...nodes);scroll.scrollTop=beforeTop+scroll.scrollHeight-beforeHeight;}
  else{messageList.replaceChildren(...nodes);scroll.scrollTop=scroll.scrollHeight;requestAnimationFrame(()=>{scroll.scrollTop=scroll.scrollHeight;});}
  setControls();
}
function renderSavedDestinations(directory){
  if(!directory||!Array.isArray(directory.items))return null;
  const section=document.createElement('details');section.className='mock-destinations';
  const summary=document.createElement('summary');summary.textContent='Saved Destinations · '+directory.items.length;section.append(summary);
  const note=document.createElement('p');note.className='mock-coverage';note.textContent=directory.availability==='UNAVAILABLE'?'Transfer recipient directory is not exposed by the bank simulator API.':'Synthetic saved recipients · Masked references only';section.append(note);
  const labels={SYNTHETIC_CARD:'Card',SYNTHETIC_ACCOUNT:'Account',SYNTHETIC_IBAN:'IBAN'};
  if(!directory.items.length&&directory.availability!=='UNAVAILABLE'){const empty=document.createElement('p');empty.textContent='No saved destinations.';section.append(empty);}
  for(const item of directory.items){
    const row=document.createElement('div');row.className='mock-row mock-destination';
    const heading=document.createElement('div');heading.className='mock-destination-heading';
    const name=document.createElement('strong');name.dir='auto';name.textContent=item.recipient;
    const kind=document.createElement('span');kind.className='mock-destination-kind';kind.textContent=labels[item.kind]||'Destination';heading.append(name,kind);row.append(heading);
    if(item.alias!==item.recipient){const alias=document.createElement('small');alias.dir='auto';alias.textContent=item.alias;row.append(alias);}
    const ref=document.createElement('code');ref.dir='ltr';ref.textContent=item.masked_reference;row.append(ref);section.append(row);
  }
  return section;
}
function renderMock(snapshot){
  mockData.replaceChildren();
  const labels={customer:'Customer',accounts:'Accounts',cards:'Cards',transactions:'Transactions',loans:'Loans',installments:'Installments'};
  const fieldLabel=k=>k.replaceAll('_',' ');
  for(const [key,label] of Object.entries(labels)){
    const result=snapshot.entities?.[key];if(!result||!Array.isArray(result.items))continue;
    const section=document.createElement('details'),summary=document.createElement('summary');summary.textContent=label+' · '+result.count;section.append(summary);
    if(result.coverage&&!result.coverage.complete){const coverage=document.createElement('p');coverage.className='mock-coverage';coverage.textContent='Partial sample: '+jalaliDate(result.coverage.from)+' — '+jalaliDate(result.coverage.to);section.append(coverage);}
    for(const row of result.items){const block=document.createElement('div');block.className='mock-row';const list=document.createElement('dl');
      for(const [field,value] of Object.entries(row)){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=fieldLabel(field);dd.textContent=typeof value==='number'?value.toLocaleString('en-US'):displayDates(String(value));list.append(dt,dd);}
      block.append(list);if(key==='cards'&&typeof renderMockCardDetails==='function')block.append(renderMockCardDetails([row.alias]));section.append(block);
    }
    if(result.summary){const p=document.createElement('p');p.textContent='Total: '+result.summary.total_balance_rial.toLocaleString('en-US')+' IRR';section.append(p);}
    const raw=document.createElement('details'),rawTitle=document.createElement('summary'),pre=document.createElement('pre');rawTitle.textContent='Raw API JSON';pre.textContent=JSON.stringify(result,null,2);raw.append(rawTitle,pre);section.append(raw);mockData.append(section);
  }
  const destinations=renderSavedDestinations(snapshot.saved_destinations);if(destinations)mockData.append(destinations);
  if(snapshot.source==='omidbank-simulator-v1'){mockStatus.textContent='OmidBank API · Read only · IRR';if(snapshot.unavailable_entities?.length){const note=document.createElement('p');note.textContent='جدول کامل اقساط برای همه وام‌ها در دسترس نیست.';mockData.append(note);}if(snapshot.loan_summaries?.length){const pre=document.createElement('pre');pre.textContent=JSON.stringify(snapshot.loan_summaries,null,2);mockData.append(pre);}return;}
  mockStatus.textContent=financialReady?'Synthetic dataset · MOCK workflows · IRR':'Synthetic dataset · Read only · IRR';
}
async function loadBankData(id,current=generation){
  mockData.replaceChildren();
  if(!bankingReady){mockStatus.textContent='Mock banking is disabled.';return;}
  if(!id){mockStatus.textContent='Select a conversation to view mock data.';return;}
  mockStatus.textContent='Loading synthetic bank data…';
  try{const snapshot=await api('/conversations/'+encodeURIComponent(id)+'/mock-banking');if(current===generation&&active?.conversation_id===id)renderMock(snapshot);}
  catch{if(current===generation&&active?.conversation_id===id)mockStatus.textContent='Mock data unavailable. Refresh to retry.';}
}
async function openChat(id,inspect=true,submitted=null){
  resetOverview();
  stopWait();
  resetMemory();resetFinancial();closeWatch();runPending=false;activeRunRef=null;resetEvaluation();pendingInteractions.clear();
  if(inspect){runSummary.reset();inspectedRun=null;$('v3-trace-feedback').textContent='';runEvents.replaceChildren();runStatus.textContent='No run selected.';graph.reset();}
  if(active?.conversation_id!==id){composer.value='';pendingDraft=null;resetSemantic();}
  resetSemantic();
  const current=++generation;
  $('v3-empty').hidden=true;
  active=null; rename.hidden=true; renderList();mockData.replaceChildren();mockStatus.textContent='Loading conversation…';
  $('v3-history').hidden=false; messageList.replaceChildren(); older.hidden=true; olderCursor=null;
  $('chat-heading').textContent='در حال بازیابی مکالمه…';chatStatus.textContent='در حال بازیابی مکالمه…';
  try{
    const path='/conversations/'+encodeURIComponent(id);
    const state=await api(path+'/state');
    const [chat,data]=await Promise.all([api(path),api(path+'/messages?limit=30')]);
    if(current!==generation)return;
    active=chat; rememberChat(chat.conversation_id); $('chat-heading').textContent=chat.title; titleInput.value=chat.title; rename.hidden=false;
    // State and chat versions must agree before controls become enabled.
    pendingInteractions=new Set(state.version===chat.state_version&&Array.isArray(state.pending_interaction_refs)?state.pending_interaction_refs:[]);
    activeRunRef=state.active_run_ref||null;runPending=Boolean(activeRunRef);
    renderMessages(data.items,false,submitted); olderCursor=data.next_cursor; older.hidden=!olderCursor;
    chatStatus.textContent=runPending?'در حال پردازش درخواست…':agentReady?(data.items.length?'':'این مکالمه هنوز پیامی ندارد.'):'Agent فعال نیست.';
    if(agentReady && (inspect || state.active_run_ref)){
      const lastRun=state.active_run_ref||data.items.at(-1)?.run_id;
      if(lastRun)watchRun(id,lastRun,Boolean(state.active_run_ref)||data.items.at(-1)?.role==='user');
    }
    const emptyChat = !data.items.length && !runPending && !olderCursor && !pendingInteractions.size && agentReady;
    if (emptyChat) {
      $('v3-empty').hidden = false;
      $('v3-history').hidden = true;
      void loadOverview();
    } else {
      void loadBankData(id,current);
    }
    renderList();
    if(financialReady)void loadFinancial();
    if(memoryPanel.open)void loadMemory();
    return true;
  }catch(error){if(current===generation){$('chat-heading').textContent='دستیار امید';showError(error,chatStatus);}}
}
async function refreshHealth(){
  if(busy)return;
  busy=true;setControls();refreshButton.disabled=true; statusNode.textContent='Checking…';
  try{
    const response=await fetch('/api/v3/health',{cache:'no-store',credentials:'same-origin'});
    if(![200,503].includes(response.status))throw new Error('Health unavailable');
    const data=await response.json();
    if(data.assistant_version!=='v3'||!['M01','M02','M03','M04','M05','M06','M07','M08','M09','M10','M11','M12','M13','M14','M15','M16','M17'].includes(data.milestone)||!Object.hasOwn(messages,data.status))throw new Error('Invalid health response');
    $('v3-version').textContent='V3 · '+data.milestone;agentReady=data.agent_available===true; $('v3-agent').textContent=agentReady?'Runtime ready':'Disabled / unavailable';$('v3-provider').textContent=data.provider??'—';bankingReady=data.banking_available===true;semanticReady=data.semantic_query_available===true;computationReady=data.computation_available===true;memoryReady=data.memory_available===true;interactionReady=data.interaction_available===true;financialReady=data.financial_workflows_available===true;omidBank=data.banking_provider==='omidbank';$('v3-banking').textContent=bankingReady?(data.banking_provider==='omidbank'?(financialReady?'OmidBank · demo workflows':'OmidBank · read only'):(financialReady?'MOCK · financial workflows':'MOCK · read only')):'Disabled / unavailable';
    $('v3-context-profile').textContent=data.context_profile??'—';$('v3-tool-catalog').textContent=data.tool_catalog_mode??'—';$('v3-workflow-first').textContent=data.workflow_first_available===true?'Available':'Disabled / unavailable';
    statusNode.textContent=data.status;environmentNode.textContent=data.environment==='MOCK'?'MOCK':'—';
    storageReady=data.persistence_available===true; $('v3-storage').textContent=data.storage_status??'disabled'; $('v3-redis').textContent=data.redis_status??'disabled';
    feedbackNode.textContent=storageReady?(agentReady?'':'دستیار فعال نیست.'):messages[data.status];
    $('v3-demo-label').textContent=financialReady?'محیط آزمایشی':'محیط آزمایشی · فقط خواندنی';
    if(storageReady){
      try {
        if (omidBank) {
          await loadProfiles();
          if (!profileName) {
            sessionReady = false;
            chooseProfile(true);
            return;
          }
        } else {
          const identity = await api('/demo-session',json('POST',{}));
          if (identity.new_identity) clearSelection();
        }
        sessionReady = true;
        document.querySelector('.workspace').hidden = false;
        await loadChats();
        const preferred = active?.conversation_id || rememberedChat();
        if (preferred && !await openChat(preferred) && sessionReady) clearSelection(true);
        if (!active) void loadOverview();
      } catch (error) {
        sessionReady=false;
        clearSelection();
        showError(error,feedbackNode);
        historyStatus.textContent=feedbackNode.textContent;
      }
    } else {
      sessionReady=false;
      clearSelection();
      historyStatus.textContent=feedbackNode.textContent;
    }
  }catch{$('v3-workflow-first').textContent='Unavailable';$('v3-context-profile').textContent='—';$('v3-tool-catalog').textContent='—';agentReady=false;bankingReady=false;semanticReady=false;computationReady=false;$('v3-banking').textContent='Unavailable';$('v3-agent').textContent='Unavailable';statusNode.textContent='unavailable';environmentNode.textContent='—';storageReady=false;sessionReady=false;clearSelection();$('v3-storage').textContent='unavailable';$('v3-redis').textContent='—';feedbackNode.textContent='ارتباط با سرور برقرار نشد. صفحه را تازه کنید.';}
  finally{
    document.querySelector('.workspace').hidden = profileDialog.open && !sessionReady;
    busy=false;refreshButton.disabled=false;setControls();
  }
}
async function goHome() {
  if (newChat.disabled || workspacePages?.close() === false) return;
  if (composer.value.trim() && !window.confirm('پیام ارسال‌نشده کنار گذاشته شود؟')) return;
  if (compact.matches) closePanels();
  clearSelection(true);
  if (!agentReady) {
    // The storage-only configuration still supports managing empty chats.
    busy=true;
    setControls();
    try {
      const chat=await api('/conversations',json('POST',{}));
      await loadChats();
      await openChat(chat.conversation_id);
    } catch(error) { showError(error,feedbackNode); }
    finally { busy=false;setControls(); }
    return;
  }
  feedbackNode.textContent='';
  void loadOverview();
  composer.focus();
}
newChat.addEventListener('click',goHome);
$('v3-home').addEventListener('click',goHome);
window.addEventListener('online',setControls);
window.addEventListener('offline',setControls);
moreChats.addEventListener('click',async()=>{if(busy||!nextCursor)return;busy=true;setControls();try{await loadChats(true);}catch(error){showError(error);}finally{busy=false;setControls();}});
saveTitle.addEventListener('click',async()=>{
  if(busy||!active)return;const chat=active;const current=generation;busy=true;setControls();
  try{const updated=await api('/conversations/'+encodeURIComponent(chat.conversation_id),json('PATCH',{title:titleInput.value,expected_version:chat.state_version}));await loadChats();if(current===generation)await openChat(updated.conversation_id);}
  catch(error){showError(error);}finally{busy=false;setControls();}
});
deleteChat.addEventListener('click',async()=>{
  if(busy||!active||runPending||!sessionReady||!storageReady)return;
  const chat=active;
  if(!window.confirm('این مکالمه از تاریخچه حذف شود؟'))return;
  busy=true;setControls();
  try{
    await api('/conversations/'+encodeURIComponent(chat.conversation_id)+'?expected_version='+encodeURIComponent(chat.state_version),{method:'DELETE'});
    clearSelection(true);
    conversations=conversations.filter(row=>row.conversation_id!==chat.conversation_id);
    renderList();
    await loadChats();
    void loadOverview();
    historyStatus.textContent='گفت‌وگو حذف شد.';
  }catch(error){showError(error);}
  finally{busy=false;setControls();}
});
older.addEventListener('click',async()=>{
  if(!active||!olderCursor)return;const current=generation;const id=active.conversation_id;older.disabled=true;
  try{const data=await api('/conversations/'+encodeURIComponent(id)+'/messages?limit=30&cursor='+encodeURIComponent(olderCursor));if(current===generation){renderMessages(data.items,true);olderCursor=data.next_cursor;older.hidden=!olderCursor;}}
  catch(error){if(current===generation)showError(error,chatStatus);}finally{older.disabled=false;}
});
function watchRun(chatId,runId,refreshOnEnd){
  closeWatch();resetEvaluation();
  runSummary.start(runId);
  const current=generation;
  inspectedRun={chatId,runId};$('v3-trace-feedback').textContent='';setControls();
  const base='/api/v3/conversations/'+encodeURIComponent(chatId)+'/runs/'+encodeURIComponent(runId);
  runStatus.textContent='Run: '+runId+' · Connecting…';
  const source=new EventSource(base+'/events');watcher=source;
  let failures=0,lastSequence=0;
  const valid=()=>current===generation&&watcher===source;
  source.onopen=()=>{if(valid())failures=0;};
  source.addEventListener('progress',event=>{
    if(!valid())return;
    const item=JSON.parse(event.data);
    if(item.sequence<=lastSequence)return;lastSequence=item.sequence;
    const li=document.createElement('li');
    runSummary.event(item);
    graph.event(item);
    if(['LLM_INPUT_CAPTURED','LLM_OUTPUT_CAPTURED'].includes(item.type))return;
    const details=Object.entries(item.payload||{}).filter(([k,v])=>!['node_id','node_type','parents','data_parents','tool_call','observation'].includes(k)&&typeof v!=='object').map(([k,v])=>k+': '+String(v)).join(' · ');
    li.textContent=item.type+(details?' · '+details:'');runEvents.append(li);
    if(runEvents.children.length>100)runEvents.firstElementChild.remove();
    runStatus.textContent='Run: '+runId+' · '+item.type;
    if(runPending)chatStatus.textContent=item.type==='RUN_QUEUED'?'در صف پردازش…':'در حال پردازش درخواست…';
  });
  source.addEventListener('end',async event=>{
    if(!valid())return;const result=JSON.parse(event.data);closeWatch();runPending=false;activeRunRef=null;stopWait();
    const bankError=({
      INVALID_TOOL_CALL: "درخواست با محدودیت‌های واردشده قابل پردازش نبود؛ لطفاً آن را دقیق‌تر بیان کنید.",
      OMIDBANK_ENTITY_UNAVAILABLE:'این نوع داده در رابط شبیه‌ساز امیدبانک در دسترس نیست.',
      OMIDBANK_INCOMPLETE_SCHEDULE:'جدول اقساط کامل در دسترس نیست.',
      OMIDBANK_READ_FAILED:'خواندن داده از شبیه‌ساز ناموفق بود.',
      OMIDBANK_EXTENSION_FAILED:'پاسخ تکمیلی شبیه‌ساز قابل تأیید نیست.',
      OMIDBANK_RECEIPT_MISMATCH:'تطبیق رسید بانک ناموفق بود.',
      OMIDBANK_MAPPING_FAILED:'داده دریافتی شبیه‌ساز ناسازگار است.'
    })[result.termination_reason];
    runStatus.textContent='Run: '+runId+' · '+result.status+(result.termination_reason?' · '+result.termination_reason:'');
    if(refreshOnEnd){
      await openChat(chatId,false);
      if(active?.conversation_id===chatId){chatStatus.textContent=result.status==='COMPLETED'?(result.termination_reason==='VERIFIED_EVIDENCE_FALLBACK'?'پاسخ کامل تأیید نشد؛ نتیجه معتبر موجود ذخیره شد.':'پاسخ ذخیره شد.'):bankError||'درخواست تکمیل نشد: '+(result.termination_reason||result.status);}
      try{await loadChats();}catch(error){showError(error);}
    }else if(active?.conversation_id===chatId && result.status!=='COMPLETED'){
      chatStatus.textContent=bankError||'آخرین درخواست تکمیل نشد: '+(result.termination_reason||result.status);
    }
    setControls();
  });
  source.addEventListener('unavailable',()=>{if(valid()){closeWatch();stopWait();runStatus.textContent='Run status unavailable. Refresh health.';chatStatus.textContent='وضعیت اجرا مشخص نیست. دکمهٔ بازیابی وضعیت گفت‌وگو را بزنید.';}});
  source.onerror=()=>{if(!valid())return;if(++failures>=3){closeWatch();stopWait();runStatus.textContent='Event stream unavailable. Refresh health.';chatStatus.textContent='ارتباط قطع شد. دکمهٔ بازیابی وضعیت گفت‌وگو را بزنید.';}else{runStatus.textContent='Reconnecting…';}};
}
async function exportTrace(runOnly){
  if(exporting||!active||!sessionReady)return;
  const chatId=active.conversation_id, run=inspectedRun;
  if(runOnly&&run?.chatId!==chatId)return;
  const current=generation, feedback=$('v3-trace-feedback');
  exporting=true;setControls();feedback.textContent='Preparing trace…';
  try{
    const path='/conversations/'+encodeURIComponent(chatId)+(runOnly?'/runs/'+encodeURIComponent(run.runId):'')+'/trace';
    const data=await api(path);
    if(current!==generation||active?.conversation_id!==chatId||(runOnly&&inspectedRun?.runId!==run.runId))return;
    const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob);
    const a=document.createElement('a');a.href=url;a.download='niusha-v3-'+(runOnly?'run-'+run.runId:'conversation-'+chatId)+'.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    feedback.textContent='Trace exported. Review synthetic data before sharing.';
  }catch(error){if(current===generation)feedback.textContent=error.status===413?'Trace exceeds export limits. Export one run instead.':'Trace export failed. Refresh health or inspect the run again.';}
  finally{exporting=false;setControls();}
}
$('v3-export-run').addEventListener('click',()=>exportTrace(true));
$('v3-export-conversation').addEventListener('click',()=>exportTrace(false));
function clientId(){const bytes=new Uint8Array(16);crypto.getRandomValues(bytes);return Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');}
async function submitMessage(){
  if (send.disabled) return;
  const content = composer.value;
  // A home visit does not create an empty conversation. Admit the first
  // message through the same versioned, idempotent path as later messages.
  resetOverview();
  if (!active) {
    busy = true;
    setControls();
    try {
      await createFromHome();
    } catch (error) {
      busy = false;
      showError(error,feedbackNode);
      setControls();
      void loadOverview();
      return;
    }
  }
  $('v3-empty').hidden = true;
  $('v3-history').hidden = false;
  chatStatus.textContent = '';
  const chat=active;
  if(!pendingDraft||pendingDraft.chatId!==chat.conversation_id||pendingDraft.content!==content){pendingDraft={chatId:chat.conversation_id,content,id:clientId(),selectionToken:financialDetail.querySelector("[data-selection-token]")?.dataset.selectionToken};}
  const draft=pendingDraft;
  const provisional=document.createElement('div'),bubble=document.createElement('article');
  bubble.className='history-message user';bubble.textContent=content;provisional.append(bubble);messageList.append(provisional);
  const started=Date.now();
  runSummary.reset();
  runSummary.displayTime(started);
  showWait(provisional,started);$('v3-history').scrollTop=$('v3-history').scrollHeight;
  busy=true;setControls();
  try{
    const run=await api('/conversations/'+encodeURIComponent(chat.conversation_id)+'/messages',json('POST',{content,client_message_id:draft.id,expected_version:chat.state_version,...(draft.selectionToken?{selection_token:draft.selectionToken}:{})}));
    composer.value='';pendingDraft=null;
    await openChat(chat.conversation_id,true,{runId:run.run_id,started});
    // If run completed between admission and read, historical inspection still shows its events.
    if(!watcher&&active?.conversation_id===chat.conversation_id)watchRun(chat.conversation_id,run.run_id,runPending);
    await loadChats();
  }catch(error){
    stopWait();provisional.remove();runSummary.reset();
    showError(error,chatStatus);
    if(error.status===409){await openChat(chat.conversation_id);if(active?.conversation_id===chat.conversation_id){composer.value=content;pendingDraft=draft;chatStatus.textContent='وضعیت مکالمه تغییر کرده است. وضعیت را بررسی کنید.';}}
  }finally{provisional.remove();if(!runPending)stopWait();busy=false;setControls();}
}
composer.addEventListener('input',setControls);
composer.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing&&!matchMedia('(pointer: coarse)').matches){event.preventDefault();submitMessage();}});
send.addEventListener('click',submitMessage);
$('v3-empty').addEventListener('click', event => {
  const action=event.target.closest('button[data-workflow]');
  if(action){
    if(action.disabled||!financialReady||composer.disabled)return;
    const source=action.hasAttribute('data-selected-account')?dashboard.sourceAccount():null;
    if(action.hasAttribute('data-selected-account')&&!source)return;
    void startTransferDraft(source);
    return;
  }
  const button = event.target.closest('button[data-prompt]');
  if (!button || button.disabled || composer.disabled) return;
  if (composer.value.trim() && !window.confirm('متن فعلی با پیشنهاد انتخابی جایگزین شود؟')) return;
  composer.value = button.dataset.prompt;
  setControls();
  void submitMessage();
});
mockRefresh.addEventListener('click',()=>{if(active&&bankingReady)void loadBankData(active.conversation_id);});
async function semanticAction(mode){
  if(!active||!semanticReady||!sessionReady||busy||semanticBusy||(mode==='compute'&&!computationReady))return;
  const chat=active.conversation_id,current=generation,serial=++semanticSerial;
  const path='/conversations/'+encodeURIComponent(chat)+'/semantic-banking';
  const valid=()=>serial===semanticSerial&&current===generation&&active?.conversation_id===chat;
  let args;
  try{
    args=mode==='next'&&semanticPage?{...semanticPage.args,cursor:semanticPage.cursor}:JSON.parse(semanticInput.value);
    if(!args||typeof args!=='object'||Array.isArray(args))throw new Error('Invalid query');
  }catch{semanticStatus.textContent='Invalid JSON object.';semanticPage=null;setControls();return;}
  semanticBusy=true;semanticPage=null;setControls();semanticStatus.textContent='Reading synthetic data…';
  try{
    const result=mode==='catalog'?await api(path+'/catalog'+(args.entity?'?entity='+encodeURIComponent(args.entity):'')):
      await api(path+(mode==='compute'?'/compute':'/query'),json('POST',args));
    if(!valid())return;
    semanticJSON.textContent=JSON.stringify(result,null,2);
    semanticStatus.textContent=mode==='catalog'?'Catalog version '+result.catalog_version:
      mode==='compute'?result.status+' · '+result.operation+' · '+result.input_count+' input rows · '+(result.complete?'snapshot':'partial coverage'):
      result.count+' rows · '+result.page.total_matches+' matching · '+(result.coverage.complete?'snapshot':'partial coverage');
    if(mode!=='catalog'&&mode!=='compute'&&result.page?.next_cursor){const next={...args};delete next.cursor;semanticPage={args:next,cursor:result.page.next_cursor};}
  }catch(error){if(valid()){semanticJSON.textContent='No result.';semanticStatus.textContent='Query rejected ('+(error.status??'network')+'). Check schema, scope or cursor.';}}
  finally{if(valid()){semanticBusy=false;setControls();}}
}
semanticInput.addEventListener('input',()=>{resetSemantic();setControls();});
$('v3-semantic-query').addEventListener('click',()=>void semanticAction('query'));
$('v3-compute-run').addEventListener('click',()=>void semanticAction('compute'));
$('v3-compute-example').addEventListener('click',()=>{semanticInput.value=JSON.stringify({query:{entity:'transactions',filter:{field:'direction',op:'EQ',value:'DEBIT'}},operation:'SUM',field:'amount_rial',group_by:['category']},null,2);resetSemantic();setControls();});
$('v3-semantic-catalog').addEventListener('click',()=>void semanticAction('catalog'));
$('v3-semantic-next').addEventListener('click',()=>{if(semanticPage)void semanticAction('next');});
function resetMemory(){memorySerial++;memoryStatus.textContent='Select a conversation.';memoryJSON.textContent='No state selected.';}
async function loadMemory(){
  const id=active?.conversation_id,serial=++memorySerial,current=generation;
  if(!id||!memoryReady||!sessionReady)return;
  memoryStatus.textContent='Loading durable memory…';
  const valid=()=>serial===memorySerial&&current===generation&&active?.conversation_id===id;
  try{
    const data=await api('/conversations/'+encodeURIComponent(id)+'/memory');
    if(!valid())return;
    memoryJSON.textContent=JSON.stringify(data,null,2);
    memoryStatus.textContent='Version '+data.version+' · '+data.task_records.length+' tasks · '+data.presentations.length+' presentations · '+data.facts.length+' entity facts · '+data.notes.length+' notes';
  }catch(error){if(valid()){memoryJSON.textContent='No result.';memoryStatus.textContent='Memory unavailable ('+(error.status??'network')+').';}}
}
// M11: trusted UI for synthetic financial operations. No model callbacks.
const finNames=Object.freeze({TRANSFER:'انتقال وجه',PAY_INSTALLMENT:'پرداخت کامل قسط',REGISTER_DESTINATION:'ثبت مقصد مصنوعی',BATCH:'گروه عملیات'});
let omidBank=false;
const finStatuses=Object.freeze({DISPATCHING:'در انتظار نتیجه بانک',UNKNOWN:'نتیجه نامشخص',WAITING_INPUT:'نیاز به اطلاعات / اصلاح',AWAITING_CONFIRMATION:'در انتظار تأیید',SUCCEEDED:'موفق',FAILED:'ناموفق',CANCELLED:'لغو شده',EXPIRED:'منقضی شده',INVALIDATED:'نامعتبر شده',PARTIAL:'موفقیت جزئی',FAILED_BATCH:'گروه ناموفق'});
const finErrors=Object.freeze({
  REQUOTE_REQUIRED:'شرایط بانکی تغییر کرده یا دوباره قابل تأیید نیست. فیش جدید بگیرید.',
  RECONCILIATION_REQUIRED:'یک عملیات بانکی قبلی هنوز نتیجه قطعی ندارد. در گفت‌وگوی مربوط به آن، نتیجه بانک را استعلام کنید؛ درخواست مالی را تکرار نکنید.',
  OTP_SESSION_EXPIRED:'نشست رمز منقضی شده است. پیش‌نمایش جدید بگیرید.',
  OTP_ALREADY_ISSUED:'برای این پیش‌نمایش قبلاً رمز درخواست شده است. وضعیت رمز را بررسی کنید.',
  OTP_UNAVAILABLE:'صدور رمز تأیید نشد. وضعیت و پیش‌نمایش را بررسی کنید.',
  BANK_REJECTED:'شبیه‌ساز درخواست را رد کرد. اطلاعات و اعتبار رمز را بررسی کنید.',
  SEQUENCE_STOPPED:'این مرحله موفق بود. آماده‌سازی مرحله بعد متوقف شد.',
  UNSUPPORTED_DESTINATION_REGISTRATION:'ثبت مستقل مقصد در این شبیه‌ساز پشتیبانی نمی‌شود.',
  TRANSFER_LIMIT:'مبلغ یا زمان انتقال با محدودیت‌های روش انتخابی سازگار نیست.',
  DESTINATION_INQUIRY_FAILED:'استعلام مقصد انجام نشد. شناسه و روش انتقال را بررسی کنید.',
  DESTINATION_EXPIRED:'اعتبار شناسه مقصد پایان یافته است. آن را دوباره وارد کنید.',
  DESTINATION_OWNERSHIP_CHANGED:'مالک مقصد با نوع انتقال انتخابی سازگار نیست.',
  UNVERIFIED_DESTINATION:'مقصد تأیید نشد.',
CONDITION_NOT_MET:'شرط موجودی برقرار نیست؛ انتقال انجام نمی‌شود.',CONDITION_DEPENDENCY_CHANGED:'تغییر مبدأ یا مبلغ انتقال شرطی نیاز به درخواست جدید دارد.',SAME_ACCOUNT:'مبدأ و مقصد یکسان‌اند.',INVALID_CARD_ACCOUNT:'کارت فعال و حساب مرتبط را بررسی کنید.',CARD_DESTINATION_REQUIRED:'برای کارت به کارت، کارت مقصد را انتخاب کنید.',INSTALLMENT_ALREADY_PAID:'قسط قبلاً پرداخت شده است.',INSTALLMENT_EXCEEDS_DEBT:'مبلغ قسط بیشتر از بدهی ثبت‌شده است.',DESTINATION_LIMIT:'سقف مقاصد آزمایشی پر شده است.',DESTINATION_ALIAS_EXISTS:'نام مقصد قبلاً ثبت شده است.',INVALID_AMOUNT_OR_UNIT:'مبلغ یا واحد معتبر نیست؛ ریال باید مضرب ده باشد.',INSUFFICIENT_FUNDS:'موجودی کافی نیست.',FUNDING_SHORTFALL:'موجودی حساب تأمین‌کننده برای جبران کسری کافی نیست.',FUNDING_DEPENDENCY_CHANGED:'اطلاعات تأمین کسری تغییر کرده است؛ پیش‌نمایش را دوباره بررسی کنید.',FUNDING_INSTALLMENT_CHANGED:'وضعیت قسط تغییر کرده است.',FUNDING_NO_LONGER_NEEDED:'دیگر نیازی به انتقال نیست.',FUNDING_PAYMENT_ACCOUNT_INACTIVE:'حساب پرداخت‌کننده فعال نیست.',BALANCE_LIMIT:'سقف موجودی آزمایشی رد شده است.',CONFIRMATION_EXPIRED:'زمان تأیید گذشته است.',DATASET_RESET:'داده آزمایشی بازنشانی شده است.'});
function finText(tag,text,cls){const el=document.createElement(tag);if(cls)el.className=cls;el.textContent=String(text??'');return el;}
function finButton(text,action,locked=false){const btn=finText('button',text);btn.type='button';btn.dataset.finLocked=String(locked);btn.addEventListener('click',action);return btn;}
function finPath(chat){return '/conversations/'+encodeURIComponent(chat)+'/financial-operations';}
function resetFinancial(){financialSerial++;financialPanel.parentElement?.classList.remove('financial-active-anchor');financialSelected=null;financialDetail.replaceChildren();financialStatus.textContent='';financialPanel.hidden=true;$('v3-financial-refresh').hidden=true;chatStatus.before(financialPanel);}
// A dashboard action is an explicit workflow selection. Only the server may
// supply the next question, options and confirmation challenge.
async function startTransferDraft(source){
  if(!financialReady||!sessionReady||busy||runPending)return;
  resetOverview();
  if(!active){
    busy=true;setControls();
    try{await createFromHome();}
    catch(error){showError(error,feedbackNode);return;}
    finally{busy=false;setControls();if(!active)void loadOverview();}
  }
  const plan={kind:'TRANSFER',transfer_method:'UNSELECTED'};
  if(source)plan.source_account_id=source;
  await submitFinancial(null,'prepare',{expected_version:active.state_version,plan});
}
function attachFinancial(id){
  if(!$('v3-empty').hidden){
    resetOverview();
    $('v3-empty').hidden=true;$('v3-history').hidden=false;chatStatus.textContent='';
  }
  const old=financialPanel.parentElement;
  if(old?.dataset.finOperation){old.classList.remove('financial-active-anchor');for(const child of old.children)if(child!==financialPanel)child.hidden=false;}
  const anchors=[...messageList.querySelectorAll('[data-fin-operation]')].filter(node=>node.dataset.finOperation===id);
  const anchor=anchors.at(-1);
  if(anchor){anchor.classList.add('financial-active-anchor');for(const child of anchor.children)if(child!==financialPanel)child.hidden=true;anchor.append(financialPanel);}
  else chatStatus.before(financialPanel);
  financialPanel.hidden=false;$('v3-financial-refresh').hidden=true;
}
function financialFailure(message){financialStatus.textContent=message;$('v3-financial-refresh').hidden=false;}

function validFin(op){return op&&op.synthetic===true&&typeof op.operation_id==='string'&&Object.hasOwn(finStatuses,op.status)&&Object.hasOwn(finNames,op.plan?.kind)&&Number.isSafeInteger(op.revision)&&Number.isSafeInteger(op.expected_version);}
function renderBatchSummary(box,op,q){
  if(!Array.isArray(q.items)||q.items.length<1||q.items.length>12||q.policy!=='STOP_ON_FAILURE')throw new Error('Invalid batch quote');
  const amount=v=>{if(!Number.isSafeInteger(v)||v<0)throw new Error('Invalid financial amount');return v.toLocaleString('fa-IR')+' ریال';};
  box.append(finText('p','ترتیب زیر قطعی است؛ در نخستین شکست، اعضای بعدی اجرا نمی‌شوند.'));
  const funding=op.plan.funding;
  if(funding)box.append(finText('p','تأمین چندحسابی با ترتیب صریح؛ مبلغ هدف '+amount(funding.amount*(funding.unit==='TOMAN'?10:1))+'، ذخیره هر منبع '+amount(funding.reserve_rial)+'، سقف هر منبع '+amount(funding.max_per_source_rial)+'، حداکثر منابع '+funding.max_sources+'؛ ترتیب منابع مجاز: '+(q.funding_sources||[]).join('، ')+'.'));
  const outcomes=op.receipt?.items;
  if(op.receipt&&(!Array.isArray(outcomes)||outcomes.length!==q.items.length))throw new Error('Invalid batch receipt');
  const statuses={SUCCEEDED:'انجام شد',SKIPPED:'شرط برقرار نبود',FAILED:'ناموفق',NOT_EXECUTED:'اجرا نشد'};
  let actual=0,planned=0,fees=0;
  for(const [i,item] of q.items.entries()){
    if(item.index!==i||!['EXECUTE','SKIP_CONDITION'].includes(item.decision)||!item.quote?.synthetic)throw new Error('Invalid batch member');
    const member=item.quote,row=finText('section','', 'response-financial');
    row.append(finText('strong',(i+1)+'. '+finNames[member.kind]+' — '+(item.decision==='EXECUTE'?'برنامه اجرا':'عدم اجرا به دلیل شرط')));
    row.append(finText('p',member.source_label+' ← '+member.target_label+(member.installment_due_date?' · '+jalaliDate(member.installment_due_date):'')+' · '+amount(member.amount_rial)+' · کارمزد '+amount(member.fee_rial)));
    if(item.condition?.type==='CATALOG'){const c=item.condition;row.append(finText('p','شرط کاتالوگ: '+c.entity+' · '+c.quantifier+' · '+JSON.stringify(c.filter)+'؛ تعداد تطابق '+c.match_count+'؛ '+(c.matched?'برقرار':'برقرار نیست')));}
    else if(item.condition){const c=item.condition;row.append(finText('p','شرط: '+c.account_label+' '+({GT:'بیشتر از',GTE:'حداقل',EQ:'برابر',NE:'نابرابر',LT:'کمتر از',LTE:'حداکثر'}[c.op]||'?')+' '+amount(c.amount_rial)+'؛ مقدار بررسی شده '+amount(c.observed_rial)+'؛ '+(c.matched?'برقرار':'برقرار نیست')));}
    if(item.decision==='EXECUTE'){planned+=member.total_debit_rial;fees+=member.fee_rial;}
    if(outcomes){const result=outcomes[i];if(result.index!==i||!Object.hasOwn(statuses,result.status))throw new Error('Invalid member outcome');row.append(finText('p','نتیجه: '+statuses[result.status]+(result.error_code?' · '+result.error_code:'')));if(result.status==='SUCCEEDED')actual+=result.receipt.quote.total_debit_rial;}
    box.append(row);
  }
  if(planned!==q.total_debit_rial||fees!==q.fee_rial)throw new Error('Invalid batch totals');
  box.append(finText('p','مجموع برداشت برنامه‌ریزی‌شده: '+amount(planned)+'؛ کارمزد: '+amount(fees)));
  if(outcomes){box.append(finText('strong','برداشت ثبت‌شده آزمایشی: '+amount(actual)));if(op.receipt.executed_count===0)box.append(finText('p','هیچ عضو مالی اجرا نشده است.'));}
}
function fundingSummary(parent,op){
  const f=op.funding_summary;if(!f)return;
  const money=n=>Number.isSafeInteger(n)&&n>=0?n.toLocaleString('fa-IR')+' ریال':'نامشخص';
  const summary=finText('div','','financial-question-context');
  summary.append(finText('strong','عملیات ۱ از ۲ — تأمین کسری قسط'));
  const dl=document.createElement('dl');dl.className='response-key-values';
  const pair=(k,v)=>dl.append(finText('dt',k),finText('dd',v));
  pair('حساب پرداخت‌کننده',f.payment_account);
  pair('موجودی حساب پرداخت‌کننده',money(f.payment_balance_rial));
  pair('قسط '+f.loan+' — '+jalaliDate(f.due_date),money(f.installment_amount_rial));
  pair('کسری لازم برای انتقال',money(f.shortfall_rial));
  pair('موجودی '+(f.funding_source||'حساب تأمین‌کننده'),money(f.funding_balance_rial));
  if(f.remaining_shortfall_rial>0)pair('کسری باقی‌مانده',money(f.remaining_shortfall_rial));
  summary.append(dl);summary.append(finText('p','عملیات ۲: پس از انتقال موفق، همین قسط از '+f.payment_account+' برای تأیید آماده می‌شود.'));
  parent.append(summary);
}
function conditionText(c){
  const summary=c.type==='CATALOG'?c.entity+' · '+c.quantifier+' · '+JSON.stringify(c.filter)+' · '+c.match_count:
    c.account_label+' · '+c.observed_rial.toLocaleString('fa-IR')+' '+c.op+' '+c.amount_rial.toLocaleString('fa-IR')+' ریال';
  return summary+' — '+(c.matched?'برقرار است':'برقرار نیست');
}
function financialAmountField(parent,op,initial){
  const form=finText('form','','financial-amount');
  const label=finText('label','مبلغ انتقال'),input=document.createElement('input');
  input.type='text';input.inputMode='numeric';input.dir='ltr';input.required=true;input.autocomplete='off';
  input.maxLength=18;input.placeholder='۰';
  if(Number.isSafeInteger(initial))input.value=initial.toLocaleString('fa-IR');
  label.append(input);
  const unitLabel=finText('label','واحد مبلغ'),unit=document.createElement('select');
  unit.required=true;
  unit.add(new Option('انتخاب واحد',''));
  unit.add(new Option('ریال','IRR'));unit.add(new Option('تومان','TOMAN'));
  unit.value=op.plan.unit||'';unitLabel.append(unit);
  const hint=finText('output','','financial-amount-preview');
  hint.setAttribute('aria-live','polite');
  const submit=finText('button','ثبت مبلغ','financial-confirm');
  submit.type='submit';
  function validate(){
    const digits=Array.from(input.value.trim(),c=>{
      const index='۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'.indexOf(c);
      return index<0?c:String(index%10);
    }).join('');
    const groups=digits.replaceAll('٬',',').split(',');
    const valid=groups.every((g,i)=>g.length>0&&Array.from(g).every(c=>'0123456789'.includes(c))&&
      (groups.length===1||(i===0?g.length<=3:g.length===3)));
    const amount=valid?Number(groups.join('')):0;
    const error=!Number.isSafeInteger(amount)||amount<1||amount>1000000000000;
    input.setCustomValidity(error?'مبلغ را به صورت عدد صحیح مثبت تا یک تریلیون وارد کنید.':'');
    const rial=amount*(unit.value==='TOMAN'?10:1);
    hint.textContent=error||!unit.value?'':rial.toLocaleString('fa-IR')+' ریال'+
      (rial%10===0?' معادل '+(rial/10).toLocaleString('fa-IR')+' تومان':'');
    return amount;
  }
  input.addEventListener('input',validate);unit.addEventListener('change',validate);
  form.addEventListener('submit',event=>{
    event.preventDefault();
    const amount=validate();
    if(submit.disabled||!form.reportValidity())return;
    void submitFinancial(op,'revise',{changes:{amount,scale:null,unit:unit.value}});
  });
  form.append(label,unitLabel,submit,hint);parent.append(form);
  if(input.value)validate();
}
function financialSummary(op){
  if(!validFin(op))throw new Error('Invalid operation');
  const box=document.createElement('section');box.className='response-financial financial-receipt';
  const header=finText('div','','financial-receipt-title');
  const title=(op.status==='AWAITING_CONFIRMATION'?'فیش ':op.status==='SUCCEEDED'?'رسید ':'')+finNames[op.plan.kind];
  const status=op.status==='AWAITING_CONFIRMATION'&&op.otp_status==='ISSUED'?'در انتظار رمز یک‌بارمصرف':finStatuses[op.status];
  header.append(finText('strong',title),finText('span',status,'financial-badge'));
  box.dataset.status=op.status;box.append(header);
  const q=op.receipt?.quote||op.quote;
  if(q?.funds_condition)box.append(finText('p','موجودی قابل برداشت '+q.funds_condition.observed_rial.toLocaleString('fa-IR')+' ریال، مبلغ لازم '+q.funds_condition.required_rial.toLocaleString('fa-IR')+' ریال — '+(q.funds_condition.matched?'کافی است':'کافی نیست')));
  if(q?.member_condition)box.append(finText('p',conditionText(q.member_condition)));
  if(q?.balance_condition){const c=q.balance_condition;const fmt=v=>v.toLocaleString('fa-IR')+' ریال';box.append(finText('p','موجودی '+c.account_label+': '+fmt(c.observed_rial)),finText('p','شرط: '+({GT:'بیشتر از',GTE:'حداقل',EQ:'برابر',NE:'نابرابر',LT:'کمتر از',LTE:'حداکثر'}[c.op])+' '+fmt(c.amount_rial)+' — '+(c.matched?'برقرار است':'برقرار نیست')));}
  const scaleFactor=({UNIT:1,THOUSAND:1000,MILLION:1000000,BILLION:1000000000})[op.plan.scale]||1;
  if(q&&q.missing?.length&&op.plan.kind==='TRANSFER'){
    if(op.draft_labels?.source_alias)box.append(finText('p','مبدأ: '+op.draft_labels.source_alias));
    if(op.draft_labels?.target_alias)box.append(finText('p','مقصد: '+op.draft_labels.target_alias));
    if(op.plan.amount!=null)box.append(finText('p','مبلغ: '+(op.plan.amount*scaleFactor*(op.plan.unit==='TOMAN'?10:1)).toLocaleString('fa-IR')+(op.plan.unit?' ریال':' (واحد هنوز مشخص نشده)')));
  } 
  if(op.plan.kind==='BATCH'&&q?.synthetic===true){renderBatchSummary(box,op,q);}
  else if(q&&q.synthetic===true){
    const dl=document.createElement('dl');dl.className='response-key-values';
    const pair=(key,v)=>{if(v!==null&&v!==undefined)dl.append(finText('dt',key),finText('dd',v));};
    const amount=v=>{if(!Number.isSafeInteger(v)||v<0)throw new Error('Invalid financial amount');return v.toLocaleString('fa-IR')+' ریال';};
    pair('مبدأ',q.source_label);pair('کارت مبدأ',q.source_card_label);pair('مقصد',q.target_label);pair('کارت مقصد',q.target_card_label);pair('روش انتقال',({INTERNAL:'انتقال داخلی',CARD_TO_CARD:'کارت به کارت',INTERBANK:'انتقال بین بانکی'})[q.transfer_method]);pair('نوع مقصد',({OWN_ACCOUNT:'حساب خودم',SYNTHETIC_ACCOUNT:'حساب مصنوعی',SYNTHETIC_CARD:'کارت مصنوعی',SYNTHETIC_IBAN:'شبای نمونه',INSTALLMENT:'قسط'})[q.target_type]);pair('سررسید',jalaliDate(q.installment_due_date));
    if(op.plan.kind!=='REGISTER_DESTINATION'){
      pair('مبلغ',amount(q.amount_rial));
      if(q.amount_rial%10===0)pair('معادل تومان',(q.amount_rial/10).toLocaleString('fa-IR')+' تومان');
      pair('کارمزد',amount(q.fee_rial));
    }
    if(omidBank){
      pair('روش بانکی',q.rail);pair('گیرنده استعلام‌شده',q.beneficiary);pair('شناسه مقصد',q.destination_mask);
      pair('کد علت آزمایشی',q.reason_code);pair('شرح',q.description||null);pair('شماره قسط',q.installment_position);
      if(op.receipt)pair('شناسه تراکنش',op.receipt.transaction_id);
    }
    if(op.receipt)pair('تاریخ نتیجه ثبت‌شده',jalaliDate(op.receipt.executed_date));
    box.append(dl);
    if(op.plan.kind!=='REGISTER_DESTINATION'){
      const total=finText('div','','financial-total');
      total.append(finText('span','مجموع برداشت'),finText('strong',amount(q.total_debit_rial)));
      box.append(total);
    }
  }
  if(op.funding_summary)fundingSummary(box,op);
  if(op.sequence_remaining&&op.status==='AWAITING_CONFIRMATION'&&!op.funding_summary)box.append(finText('p','پس از انجام این عملیات، مرحله بعدی را شروع می‌کنیم.','financial-question-context'));
  if(op.error_code)box.append(finText('p',finErrors[op.error_code]||'عملیات نیاز به بررسی دارد.','interaction-error'));
  if(op.generation_valid===false)box.append(finText('p','این عملیات متعلق به نسل قبلی داده آزمایشی است. رسید تاریخی معتبر است ولی داده فعلی متفاوت است.'));
  if(op.needs_revision)box.append(finText('p','پیش‌نمایش قدیمی شده است؛ برای دریافت تأیید جدید، اصلاح و آماده‌سازی را انجام دهید.'));
  return box;
}
function renderFinancialResume(anchor,pending){
  anchor.querySelector('.financial-resume')?.remove();
  const box=finText('div','','financial-resume');
  box.append(finText('p',pending.length===1?'عملیات قبلی هنوز تکمیل نشده است. ادامه می‌دهید؟':'عملیات‌های ناتمام؛ کدام را ادامه می‌دهید؟'));
  const actions=finText('div','','financial-step-options');
  for(const op of pending){
    const button=finButton('ادامه '+finNames[op.plan.kind]+(pending.length>1?' — '+(pending.indexOf(op)+1).toLocaleString('fa-IR'):''),()=>{void openFinancialOperation(op.operation_id);box.remove();});
    button.classList.add('financial-resume-action');actions.append(button);
  }
  const later=finButton('فعلاً نه',()=>box.remove());later.classList.add('financial-resume-action');actions.append(later);
  box.append(actions);anchor.append(box);
}
async function loadFinancial(){
  if(!financialReady||!active)return;
  const chat=active.conversation_id,serial=++financialSerial;
  try{
    const result=await api(finPath(chat));if(serial!==financialSerial||active?.conversation_id!==chat)return;
    if(!Array.isArray(result.items)||result.items.some(op=>!validFin(op)))throw new Error('Invalid operation list');
    // Only auto-open a visible operation. Older receipts keep their immutable
    // text and can be opened explicitly. A pending draft can be recovered even
    // when its original message is outside the current page.
    const visible=[...messageList.querySelectorAll('[data-fin-operation]')].map(n=>n.dataset.finOperation);
    // An unrelated completed answer must not reopen an earlier draft inline.
    // Resume is explicit and fetches the authoritative scoped operation again.
    const last=messageList.lastElementChild?.querySelector('.history-message');
    const pending=result.items.filter(o=>['WAITING_INPUT','AWAITING_CONFIRMATION'].includes(o.status)&&o.generation_valid);
    if(last?.classList.contains('assistant')&&!last.querySelector('[data-fin-operation]')&&pending.length){
      renderFinancialResume(last,pending);setControls();return;
    }
    const op=result.items.find(o=>['UNKNOWN','DISPATCHING'].includes(o.status))||result.items.find(o=>visible.includes(o.operation_id)&&['WAITING_INPUT','AWAITING_CONFIRMATION'].includes(o.status)&&o.generation_valid)
      ||result.items.find(o=>visible.includes(o.operation_id))
      ||result.items.find(o=>['WAITING_INPUT','AWAITING_CONFIRMATION'].includes(o.status)&&o.generation_valid);
    if(!op)return;
    const fresh=await api(finPath(chat)+'/'+encodeURIComponent(op.operation_id));
    if(serial!==financialSerial||active?.conversation_id!==chat)return;
    attachFinancial(op.operation_id);renderFinancialDetail(fresh);financialStatus.textContent='';setControls();
  }catch{if(serial===financialSerial&&active?.conversation_id===chat){financialDetail.replaceChildren();financialPanel.hidden=false;financialFailure('وضعیت عملیات قابل بازیابی نیست.');}}
}
async function openFinancialOperation(id){
  if(!financialReady||!active||busy||runPending)return;
  const chat=active.conversation_id,serial=++financialSerial;attachFinancial(id);financialSelected=id;financialDetail.replaceChildren();financialStatus.textContent='در حال بازیابی…';
  try{const op=await api(finPath(chat)+'/'+encodeURIComponent(id));if(serial!==financialSerial||active?.conversation_id!==chat)return;renderFinancialDetail(op);financialStatus.textContent='';financialPanel.scrollIntoView({block:'nearest',behavior:'smooth'});}
  catch{if(serial===financialSerial&&active?.conversation_id===chat){financialDetail.replaceChildren();financialFailure('نتیجه نامشخص است؛ وضعیت را بازیابی کنید.');}}
}
function renderFinancialDetail(op,demoCode=null){
  if(!validFin(op))throw new Error('Invalid operation');
  financialSelected=op.operation_id;
  // Edit menus are server-scoped projections of this exact draft revision.
  // Opening one is local UI only; selecting a value uses the trusted revise event.
  function appendEditControls(parent){
    if(!op.generation_valid||!['WAITING_INPUT','AWAITING_CONFIRMATION'].includes(op.status)||!Array.isArray(op.edit_controls)||!op.edit_controls.length)return;
    const group=finText('div','','financial-edit-controls');
    group.append(finText('p','تغییر اطلاعات انتخاب‌شده','financial-edit-label'));
    const buttons=finText('div','','financial-edit-actions');
    for(const control of op.edit_controls){
      if(typeof control.label!=='string'||typeof control.prompt!=='string'||!Array.isArray(control.options))continue;
      const button=finButton(control.label,()=>showEditControl(control));
      button.classList.add('financial-edit-action');button.title=String(control.value??'');buttons.append(button);
    }
    if(buttons.childElementCount){group.append(buttons);parent.append(group);}
  }
  function showEditControl(control){
    const question=finText('div','','financial-question financial-edit-question');
    question.append(finText('p',control.prompt,'financial-question-text'));
    if(control.value!=null)question.append(finText('p','انتخاب فعلی: '+control.value,'financial-question-context'));
    const choices=finText('div','','financial-step-options');
    for(const option of control.options){
      if(typeof option.label!=='string'||!option.changes||typeof option.changes!=='object')continue;
      const button=finButton(option.label,()=>void submitFinancial(op,'revise',{changes:option.changes}),option.disabled===true);
      button.classList.add('financial-option');choices.append(button);
    }
    if(control.slot==='amount'&&control.input_kind==='amount'){
      financialAmountField(choices,op,control.input_value);
    }else if(!control.options.some(option=>option.disabled!==true)){
      choices.append(finText('p','در حال حاضر گزینه جایگزین قابل انتخابی وجود ندارد.','financial-question-context'));
    }
    const back=finButton('بازگشت',()=>renderFinancialDetail(op,demoCode));back.classList.add('financial-edit-back');choices.append(back);
    question.append(choices);appendEditControls(question);financialDetail.replaceChildren(question);setControls();
  }
  // Slot questions are conversational text, NOT an incomplete receipt.
  const step=op.status==='WAITING_INPUT'&&op.generation_valid?op.next_step:null;
  if(step&&typeof step.prompt==='string'&&Array.isArray(step.options)){
    const question=finText('div','','financial-question');
    if(op.selection_token)question.dataset.selectionToken=op.selection_token;
    const parts=[];let prompt=step.prompt;
    if(op.funding_summary)fundingSummary(question,op);
    if(op.plan.kind==='TRANSFER'){
      const condition=op.quote?.balance_condition||op.plan.balance_condition;
      if(condition){
        const comparison={GT:'بیشتر از',GTE:'حداقل',EQ:'برابر با',NE:'نابرابر با',LT:'کمتر از',LTE:'حداکثر'}[condition.op];
        parts.push('شرط انتقال، موجودی مبدأ '+comparison+' '+condition.amount_rial.toLocaleString('fa-IR')+' ریال.');
        if(typeof condition.matched==='boolean')parts.push(condition.matched?'شرط در بررسی فعلی برقرار است.':'شرط برقرار نیست.');
      }
      const a=op.draft_labels?.source_alias,b=op.draft_labels?.target_alias;
      const route=[a?'از '+a:'',b?'به '+b:''].filter(Boolean).join(' ');
      if(op.sequence_remaining)parts.push('ابتدا انتقال وجه'+(route?' '+route:'')+' را تکمیل می‌کنیم.');
      else if(route)parts.push('انتقال وجه '+route+'.');
      const factor=({UNIT:1,THOUSAND:1000,MILLION:1000000,BILLION:1000000000})[op.plan.scale]||1;
      const value=op.plan.amount*factor*(op.plan.unit==='TOMAN'?10:1);
      if(op.plan.amount!=null&&Number.isSafeInteger(value)){
        const amount=value.toLocaleString('fa-IR');
        if(step.slot==='unit'&&!op.plan.unit)prompt='منظورتان از مبلغ '+amount+'، ریال است یا تومان؟';
        else if(op.plan.unit&&op.plan.scale!=='AMBIGUOUS')parts.push('مبلغ انتقال: '+amount+' ریال.');
      }
    }else if(op.sequence_remaining)parts.push('ابتدا '+finNames[op.plan.kind]+' را تکمیل می‌کنیم.');
    if(parts.length&&!op.funding_summary)question.append(finText('p',parts.join(' '),'financial-question-context'));
    if(op.error_code&&!step.recovery)question.append(finText('p',finErrors[op.error_code]||'عملیات نیاز به بررسی دارد.','interaction-error'));
    question.append(finText('p',prompt,'financial-question-text'));
    const choices=finText('div','','financial-step-options');
    if(step.slot==='ranked_selection'){
      const selected=new Set(), entries=[];
      const total=finText('p','','financial-question-context');
      const proceed=finButton('شروع پرداخت مرحله‌ای',()=>void submitFinancial(op,'revise',{changes:{ranked_selection:[...selected]}}));
      function refresh(){
        const sum=entries.filter(e=>selected.has(e.option.id)).reduce((n,e)=>n+e.option.amount_rial,0);
        total.textContent='مجموع انتخاب: '+sum.toLocaleString('fa-IR')+' ریال | موجودی: '+step.balance_rial.toLocaleString('fa-IR')+' ریال';
        for(const e of entries){e.input.disabled=!selected.has(e.option.id)&&(e.option.disabled||sum+e.option.amount_rial>step.balance_rial);e.input.dataset.finLocked=String(e.input.disabled);}
        proceed.disabled=!selected.size||sum>step.balance_rial;proceed.dataset.finLocked=String(proceed.disabled);
      }
      for(const option of step.options){const label=finText('label',option.label),input=document.createElement('input');input.type='checkbox';label.prepend(input);choices.append(label);entries.push({option,input});input.addEventListener('change',()=>{if(input.checked)selected.add(option.id);else selected.delete(option.id);refresh();});}
      if(step.options.every(o=>!o.disabled)&&step.options.reduce((n,o)=>n+o.amount_rial,0)<=step.balance_rial){for(const e of entries){selected.add(e.option.id);e.input.checked=true;}}
      choices.append(total,proceed);refresh();
    }else for(const option of step.options){
      if(typeof option.label!=='string'||!option.changes||typeof option.changes!=='object')throw new Error('Invalid workflow option');
      const button=finButton(option.label,()=>void submitFinancial(op,'revise',{changes:option.changes}),option.disabled===true);
      button.classList.add('financial-option');choices.append(button);
    }
    if(step.input_kind==='amount'&&step.slot==='amount'){
      financialAmountField(choices,op);
    }else if(step.input_kind==='destination'&&['CARD','ACCOUNT','IBAN'].includes(step.reference_kind)){
      const label=finText('label',({CARD:'شماره کارت',ACCOUNT:'شماره حساب',IBAN:'شماره شبا'})[step.reference_kind]);
      const input=document.createElement('input');input.type='text';input.autocomplete='off';input.dir='ltr';input.maxLength=34;
      const demo=({CARD:'0000000000000123',ACCOUNT:'0000000123',IBAN:'IR000000000000000000000123'})[step.reference_kind];
      input.placeholder=omidBank?'':demo;label.append(input);choices.append(label,finText('small',omidBank?'فقط شناسه شبیه‌ساز امیدبانک را وارد کنید.':'فقط شناسه نمونه، مانند '+demo+'؛ شماره واقعی وارد نکنید.'),finButton('ثبت مقصد',()=>{
        const v=input.value.trim().replace(/[۰-۹]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.indexOf(c))).replace(/[٠-٩]/g,c=>String('٠١٢٣٤٥٦٧٨٩'.indexOf(c))).replace(/[\s-]/g,'').toUpperCase();
        const regex=omidBank?({CARD:/^[0-9]{16}$/,ACCOUNT:/^[0-9]{8,20}$/,IBAN:/^IR[0-9]{24}$/})[step.reference_kind]:({CARD:/^0000[0-9]{12}$/,ACCOUNT:/^0000[0-9]{6,14}$/,IBAN:/^IR00[0-9]{22}$/})[step.reference_kind];
        if(!regex.test(v)||(!omidBank&&!/[1-9]/.test(v.slice(4)))){input.setCustomValidity('شناسه نمونه معتبر نیست.');input.reportValidity();return;}
        input.setCustomValidity('');input.value='';void submitFinancial(op,'revise',{changes:{destination_input:v}});
      }));input.addEventListener('input',()=>input.setCustomValidity(''));
    }else if(!step.options.length&&!step.recovery)choices.append(finText('p','گزینه مناسبی در دسترس نیست. اطلاعات جدید را در چت وارد کنید.'));
    {
      const stop=finButton(step.recovery&&op.plan.kind==='PAY_INSTALLMENT'?'فعلاً پرداخت نکن':'لغو عملیات',()=>void submitFinancial(op,'cancel',{}));
      stop.classList.add('financial-option','financial-recovery-stop');choices.append(stop);
    }
    question.append(choices);appendEditControls(question);financialDetail.replaceChildren(question);setControls();return;
  }
  // Final, validated preview/receipt is the only place for edit/cancel.
  const box=financialSummary(op);financialDetail.replaceChildren(box);
  if(['UNKNOWN','DISPATCHING'].includes(op.status)){
    box.append(finButton('استعلام نتیجه بانک',()=>void openFinancialOperation(op.operation_id)));
  }
  if(op.next_operation_id)box.append(finButton('مشاهده مرحله بعد',()=>void openFinancialOperation(op.next_operation_id)));
  if(op.status==='WAITING_INPUT'&&op.generation_valid){
    // Legacy/error drafts with no actionable step retain an explicit recovery
    // path; do not pretend they are a confirmable receipt.
    box.classList.remove('financial-receipt');box.classList.add('financial-question');
    box.append(omidBank?finButton('به‌روزرسانی فیش',()=>void submitFinancial(op,'revise',{changes:{}})):finButton('تکمیل اطلاعات',()=>void openFinancialForm(op)),finButton('لغو عملیات',()=>void submitFinancial(op,'cancel',{})));appendEditControls(box);setControls();return;
  }
  if(op.status==='AWAITING_CONFIRMATION'&&op.generation_valid){
    const actions=document.createElement('div');actions.className='interaction-actions financial-receipt-actions';
    if(op.confirmable===true&&typeof op.challenge==='string'&&typeof op.digest==='string'&&Date.parse(op.expires_at)>Date.now()){
      box.append(finText('p','فقط همین پیش‌نمایش تأیید می‌شود. اعتبار پیش‌نمایش تا: '+new Date(op.expires_at).toLocaleString('fa-IR-u-ca-persian',{timeZone:'UTC'})+' UTC'));
      if(omidBank){
        const approve=values=>submitFinancial(op,'confirm',{action:'CONFIRM_OMIDBANK',challenge:op.challenge,digest:op.digest,...values});
        if(op.otp_status==='NOT_REQUIRED'&&op.quote.otp_required===false){
          actions.append(finButton('تأیید و اجرا در شبیه‌ساز',()=>void approve({})));
        }else if(op.otp_status==='NOT_ISSUED'){
          actions.append(finButton('درخواست رمز از شبیه‌ساز',()=>void requestMockOtp(op)));
        }else if(op.otp_status==='EXPIRED'){
          box.append(finText('p','نشست رمز معتبر نیست. فیش را به‌روزرسانی کنید.'));
        }else if(op.otp_status==='ISSUED'){
          const fields={};
          const add=(name,title,pattern,maxLength)=>{
            const label=finText('label',title),input=document.createElement('input');
            input.type='password';input.inputMode='numeric';input.autocomplete='off';input.required=true;
            input.pattern=pattern;input.maxLength=maxLength;fields[name]=input;label.append(input);actions.append(label);
          };
          add('otp','رمز شبیه‌ساز','[0-9]{4,10}',10);
          if(op.quote.rail==='CARD_TO_CARD'){
            add('cvv2','CVV2 آزمایشی','[0-9]{3,4}',4);
            add('expire_year','سال انقضا (دو رقم)','[0-9]{2}',2);
            add('expire_month','ماه انقضا','0[1-9]|1[0-2]',2);
          }
          actions.append(finButton('تأیید و اجرا',()=>{
            if(Date.parse(op.otp_expires_at)<=Date.now()){financialStatus.textContent='زمان رمز پایان یافته است.';return;}
            const values={};
            for(const [name,input] of Object.entries(fields)){
              input.value=input.value.replace(/[۰-۹٠-٩]/g,c=>String(c.charCodeAt(0)%16));
              if(!input.reportValidity())return;
              values[name]=input.value;
            }
            for(const input of Object.values(fields))input.value='';
            void approve(values);
          }));
        }
        actions.append(finButton('به‌روزرسانی فیش',()=>void submitFinancial(op,'revise',{changes:{}})));
        if(op.plan.kind==='TRANSFER'){
          const desc=document.createElement('input');desc.maxLength=80;desc.placeholder='شرح انتقال آزمایشی';desc.value=op.quote.description||'';
          actions.append(desc,finButton('ثبت شرح و بازبینی',()=>void submitFinancial(op,'revise',{changes:{description:desc.value||null}})));
        }
      }else if(op.otp_status==='NOT_ISSUED'){
        const confirm=finButton('تأیید',()=>void requestMockOtp(op));confirm.classList.add('financial-confirm');actions.append(confirm);
      }else if(op.otp_status==='ISSUED'&&Date.parse(op.otp_expires_at)>Date.now()){
        const inbox=finText('section','', 'response-financial');inbox.append(finText('strong','رمز تأیید'));
        inbox.append(finText('small','کد محیط Mock: 1234'));
        const label=finText('label','رمز چهاررقمی'),input=document.createElement('input');input.type='text';input.inputMode='numeric';input.autocomplete='off';input.maxLength=4;input.dir='ltr';label.append(input);inbox.append(label);
        const error=finText('p',op.otp_error?'رمز صحیح نیست؛ دوباره بررسی کنید.':'','interaction-error');inbox.append(error);
        const btn=finButton('تأیید رمز',()=>{const otp=input.value.replace(/[۰-۹٠-٩]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.includes(c)?'۰۱۲۳۴۵۶۷۸۹'.indexOf(c):'٠١٢٣٤٥٦٧٨٩'.indexOf(c)));if(!/^[0-9]{4}$/.test(otp)){error.textContent='رمز چهاررقمی را وارد کنید.';return;}input.value='';void submitFinancial(op,'confirm',{action:'CONFIRM_MOCK',challenge:op.challenge,digest:op.digest,otp});});
        inbox.append(btn);box.append(inbox);
      }else box.append(finText('p','رمز منقضی یا مسدود شده است؛ پیش‌نمایش را اصلاح کنید.'));

    }
    if(!op.confirmable){
      box.append(finText('p','برای ادامه، اطلاعات و پیش‌نمایش را به‌روز کنید.'));
      actions.append(finButton('به‌روزرسانی فیش',()=>void submitFinancial(op,'revise',{changes:{}})));
    }
    if(!omidBank&&!op.funding_summary)actions.append(finButton('ویرایش',()=>void openFinancialForm(op)));
    const cancel=finButton('لغو',()=>void submitFinancial(op,'cancel',{}));
    cancel.classList.add('financial-cancel');actions.append(cancel);
    if(omidBank&&op.confirmable&&['NOT_REQUIRED','NOT_ISSUED','ISSUED'].includes(op.otp_status)){
      actions.querySelector('button')?.classList.add('financial-confirm');
    }
    box.append(actions);appendEditControls(box);
  }setControls();
}
async function requestMockOtp(op){
  if(!active||busy||runPending||!financialReady)return;
  const chat=active.conversation_id;busy=true;setControls();financialDetail.replaceChildren();
  financialStatus.textContent='در حال آماده‌سازی رمز…';
  let issued=null,fresh=null,recoveryCode=null;
  try{issued=await api(finPath(chat)+'/'+encodeURIComponent(op.operation_id)+'/issue-otp',json('POST',{expected_version:op.expected_version,revision:op.revision,digest:op.digest,challenge:op.challenge}));}catch(error){recoveryCode=error.code;}
  try{fresh=await api(finPath(chat)+'/'+encodeURIComponent(op.operation_id));}catch{}
  finally{busy=false;setControls();}
  if(active?.conversation_id!==chat)return;
  if(validFin(fresh)){
    const code=issued?.synthetic===true&&issued.operation_id===fresh.operation_id&&issued.revision===fresh.revision?issued.demo_code:null;
    renderFinancialDetail(fresh,code);
    financialStatus.textContent=fresh.otp_status==='ISSUED'?'':(Object.hasOwn(finErrors,recoveryCode)?finErrors[recoveryCode]:'رمز صادر نشد؛ وضعیت را بررسی کنید.');
  }else financialFailure('وضعیت نامشخص است؛ فقط وضعیت را بازیابی کنید.');
}
async function openFinancialForm(op=null){
  if(!financialReady||!active||busy||runPending)return;const chat=active.conversation_id,serial=++financialSerial;financialDetail.replaceChildren();
  try{
    const opts=await api(finPath(chat)+'/options');if(serial!==financialSerial||active?.conversation_id!==chat)return;
    const form=document.createElement('form'),fields=document.createElement('div');form.className='response-financial';fields.className='financial-fields';
    const select=(label,choices,value='')=>{const l=finText('label',label),s=document.createElement('select');const empty=finText('option','انتخاب نشده');empty.value='';s.append(empty);for(const [v,t] of choices){const o=finText('option',t);o.value=v;s.append(o);}s.value=value||'';l.append(s);return [l,s];};
    const [kindLabel,kind]=select('نوع عملیات',Object.entries(finNames).filter(([k])=>!omidBank||['TRANSFER','PAY_INSTALLMENT'].includes(k)),op?.plan.kind);if(op)kind.dataset.finLocked='true';form.append(kindLabel,fields);
    let gather=()=>null;
    function build(){
      fields.replaceChildren();const k=kind.value,p=op?.plan||{};
      const accounts=opts.accounts.map(a=>[a.account_id,a.alias+' · '+a.balance_rial.toLocaleString('fa-IR')+' ریال']);
      if(k==='BATCH'){
        fields.append(finText('p','اعضای گروه را به ترتیب وارد کنید. شناسه‌ها از فهرست مجاز زیر هستند. پیش‌نمایش برای همه اعضا الزامی است و هیچ اجرا در این فرم انجام نمی‌شود.'));
        const directory=finText('details','');directory.append(finText('summary','شناسه‌های آزمایشی مجاز'));
        const entries=finText('pre',JSON.stringify({accounts:opts.accounts.map(a=>({id:a.account_id,alias:a.alias})),destinations:opts.destinations.map(a=>({id:a.destination_id,alias:a.alias})),installments:opts.installments.map(a=>({id:a.installment_id,due:jalaliDate(a.due_date),status:a.status}))},null,2),'inspector-json');directory.append(entries);fields.append(directory);
        const editor=document.createElement('textarea');editor.rows=12;editor.maxLength=14000;editor.dir='ltr';editor.dataset.finEditor='true';
        const template={kind:'BATCH',policy:'STOP_ON_FAILURE',members:[{plan:{kind:'TRANSFER',source_account_id:opts.accounts[0]?.account_id??null,destination_account_id:opts.accounts[1]?.account_id??null,amount:1000,unit:'TOMAN'},condition:null}],funding:null};
        editor.value=JSON.stringify(op?.plan.kind==='BATCH'?op.plan:template,null,2);fields.append(editor);
        const help=finText('details','');help.append(finText('summary','نمونه شرط و تأمین چندحسابی'),finText('pre',JSON.stringify({condition:{account_id:opts.accounts[0]?.account_id,op:'GTE',amount_rial:10000},funding:{source_account_ids:opts.accounts.slice(0,2).map(a=>a.account_id),destination_account_id:opts.accounts[2]?.account_id,amount:1000,unit:'TOMAN',reserve_rial:0,max_per_source_rial:1000000000,max_sources:2}},null,2),'inspector-json'));fields.append(help);
        gather=()=>{try{const value=JSON.parse(editor.value);if(!value||value.kind!=='BATCH'||value.policy!=='STOP_ON_FAILURE')throw new Error();return value;}catch{financialStatus.textContent='ساختار JSON گروه نامعتبر است.';return null;}};
      }else if(k==='TRANSFER'){
        const [sl,source]=select('حساب مبدأ',accounts,p.source_account_id),[dl,dest]=select('مقصد',[...opts.accounts.map(a=>['account|'+a.account_id,a.alias+' (حساب خودم)']),...opts.destinations.map(a=>['destination|'+a.destination_id,a.alias+' (مصنوعی)'])],p.destination_account_id?'account|'+p.destination_account_id:p.destination_id?'destination|'+p.destination_id:'');
        const al=finText('label','مبلغ صحیح'),amount=document.createElement('input');amount.type='number';amount.min='1';amount.max='1000000000000';amount.step='1';amount.value=p.amount==null?'':p.amount*(({UNIT:1,THOUSAND:1000,MILLION:1000000,BILLION:1000000000})[p.scale]||1);al.append(amount);
        const [ul,unit]=select('واحد',[['TOMAN','تومان'],['IRR','ریال']],p.unit);const [ml,method]=select('روش انتقال',[['INTERNAL','انتقال داخلی'],['CARD_TO_CARD','کارت به کارت']],p.transfer_method);fields.append(sl,dl,al,ul,ml);
        gather=()=>({kind:k,source_account_id:source.value||null,destination_account_id:dest.value.startsWith('account|')?dest.value.slice(8):null,destination_id:dest.value.startsWith('destination|')?dest.value.slice(12):null,amount:amount.value===''?null:Number(amount.value),unit:unit.value||null,scale:null,transfer_method:method.value||'UNSELECTED',source_card_id:source.value===p.source_account_id?(p.source_card_id??null):null,destination_card_id:dest.value==='account|'+p.destination_account_id?(p.destination_card_id??null):null});
      }else if(k==='PAY_INSTALLMENT'){
        const [sl,source]=select('حساب مبدأ',accounts,p.source_account_id);
        const loans=new Map(opts.loans.map(l=>[l.loan_id,l.alias]));const [il,inst]=select('قسط کامل',opts.installments.filter(i=>i.status!=='PAID'||i.installment_id===p.installment_id).map(i=>[i.installment_id,loans.get(i.loan_id)+' · '+jalaliDate(i.due_date)+' · '+i.amount_rial.toLocaleString('fa-IR')+' ریال'+(i.status==='PAID'?' (پرداخت شده)':'')]),p.installment_id);fields.append(sl,il);gather=()=>({kind:k,source_account_id:source.value||null,installment_id:inst.value||null,loan_id:opts.installments.find(i=>i.installment_id===inst.value)?.loan_id??p.loan_id??null});
      }else if(k==='REGISTER_DESTINATION'){
        const al=finText('label','نام کاملاً ساختگی مقصد'),alias=document.createElement('input');alias.maxLength=80;alias.value=p.alias??'';al.append(alias);const [kl,dk]=select('نوع مقصد',[['SYNTHETIC_ACCOUNT','حساب مصنوعی'],['SYNTHETIC_CARD','کارت مصنوعی']],p.destination_kind);fields.append(al,kl);gather=()=>({kind:k,alias:alias.value.trim()||null,destination_kind:dk.value||null});
      }else gather=()=>null;
    }kind.addEventListener('change',build);build();const submit=finText('button',op?'ثبت اصلاح و صدور پیش‌نمایش':'آماده‌سازی (بدون اجرا)');submit.type='submit';form.append(submit);form.addEventListener('submit',event=>{event.preventDefault();const plan=gather();if(!plan)return;if(op){const changes={};for(const [k,v] of Object.entries(plan))if(!['kind','policy'].includes(k)&&JSON.stringify(op.plan[k]??null)!==JSON.stringify(v))changes[k]=v;void submitFinancial({...op,expected_version:opts.expected_version},'revise',{changes});}else void submitFinancial(null,'prepare',{expected_version:opts.expected_version,plan});});financialDetail.replaceChildren(form);setControls();
  }catch{if(serial===financialSerial){financialStatus.textContent='اطلاعات فرم قابل بازیابی نیست.';}}
}
async function submitFinancial(op,action,extra){
  if(!active||busy||runPending||!financialReady)return;
  const chat=active.conversation_id,id=op?.operation_id;busy=true;setControls();financialDetail.replaceChildren();financialStatus.textContent='در حال ثبت…';
  let result=null,uncertain=false,recoveryCode=null;
  try{const path=finPath(chat)+(id?'/'+encodeURIComponent(id)+'/'+action:'');result=await api(path,json('POST',{client_event_id:clientId(),...(op?{expected_version:op.expected_version,revision:op.revision}:{}),...extra}));}
  catch(error){uncertain=true;recoveryCode=error.code;/* No automatic POST retry; reconcile only. */if(id)try{result=await api(finPath(chat)+'/'+encodeURIComponent(id));}catch{}}
  try{await openChat(chat,false);await loadChats();}catch{}
  finally{busy=false;setControls();}
  if(active?.conversation_id!==chat)return;
  financialSerial++;
  if(result&&validFin(result)&&result.next_operation_id&&result.status==='SUCCEEDED'){await openFinancialOperation(result.next_operation_id);return;}
  if(result&&validFin(result)){attachFinancial(result.operation_id);renderFinancialDetail(result);financialStatus.textContent=Object.hasOwn(finErrors,recoveryCode)?finErrors[recoveryCode]:result.otp_error?'رمز صحیح نیست؛ عملیات اجرا نشده است.':uncertain?(omidBank?'درخواست تأیید نشد. وضعیت و پیش‌نمایش را بررسی کنید.':'وضعیت ثبت‌شده بازیابی شد.'):'';}
  else{attachFinancial(id);financialDetail.replaceChildren();financialSelected=id||null;financialFailure(Object.hasOwn(finErrors,recoveryCode)?finErrors[recoveryCode]:'نتیجه نامشخص است؛ درخواست را تکرار نکنید.');}
}
$('v3-financial-refresh').addEventListener('click',()=>{if(financialSelected)void openFinancialOperation(financialSelected);else void loadFinancial();});

// M13 navigation recovery (tab-local ID only; no message or credential storage).
function rememberChat(id){try{if(id)sessionStorage.setItem('niusha-v3-chat',id);else sessionStorage.removeItem('niusha-v3-chat');}catch{}}
function rememberedChat(){try{return sessionStorage.getItem('niusha-v3-chat');}catch{return null;}}
$('v3-recover-chat').addEventListener('click',async()=>{if(!active||busy)return;const chat=active.conversation_id;busy=true;setControls();try{await openChat(chat);}finally{busy=false;setControls();}});
$('v3-cancel-run').addEventListener('click',async()=>{
  if(!active||!activeRunRef||busy)return;const chat=active.conversation_id,run=activeRunRef;
  if(!window.confirm('پردازش درخواست متوقف شود؟ این کار هیچ عملیات مالی ثبت‌شده‌ای را برنمی‌گرداند.'))return;
  busy=true;setControls();try{await api('/conversations/'+encodeURIComponent(chat)+'/runs/'+encodeURIComponent(run)+'/cancel',json('POST',{action:'CANCEL_RUN'}));}
  catch{chatStatus.textContent='نتیجه لغو نامشخص است؛ فقط وضعیت را بازیابی کنید.';}
  finally{try{await openChat(chat);}finally{busy=false;setControls();}}
});
$('v3-mock-reset').addEventListener('click',async()=>{
  if(!active||busy||runPending||!financialReady)return;
  if(!window.confirm('تمام داده بانکی آزمایشی این هویت بازنشانی می‌شود؛ پیش‌نمایش‌های معوق در همه چت‌ها نامعتبر می‌شوند و رسیدهای تاریخی حفظ می‌شوند. ادامه؟'))return;
  const chat=active.conversation_id,version=active.state_version;busy=true;setControls();let ok=false;
  try{await api('/conversations/'+encodeURIComponent(chat)+'/mock-reset',json('POST',{action:'RESET_MOCK_DATA',expected_version:version}));ok=true;}catch{}
  finally{try{await openChat(chat);await loadChats();}finally{busy=false;setControls();}}
  historyStatus.textContent=ok?'داده آزمایشی بازنشانی شد.':'نتیجه بازنشانی نامشخص است؛ درخواست را خودکار تکرار نکنید.';
});
$('v3-export-history').addEventListener('click',async()=>{
  if(!active||exporting||busy)return;const chat=active.conversation_id,current=generation;exporting=true;setControls();
  try{const data=await api('/conversations/'+encodeURIComponent(chat)+'/history-export');if(current!==generation)return;const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='niusha-v3-history.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  catch{if(current===generation)historyStatus.textContent='دریافت تاریخچه ممکن نشد.';}finally{exporting=false;setControls();}
});
// M14 sanitized recorded-event replay. The timeline slider never calls a tool.
function resetEvaluation(){evaluationRows=[];$('v3-evaluation').hidden=true;$('v3-evaluation-json').textContent='';$('v3-replay-event').textContent='';$('v3-replay-position').disabled=true;}
function showReplayEvent(){const i=Number($('v3-replay-position').value);$('v3-replay-event').textContent=evaluationRows[i]?JSON.stringify(evaluationRows[i],null,2):'No recorded event.';}
$('v3-replay-position').addEventListener('input',showReplayEvent);
$('v3-evaluate-run').addEventListener('click',async()=>{
  if(!active||busy||exporting||inspectedRun?.chatId!==active.conversation_id)return;
  const run=inspectedRun,current=generation;exporting=true;setControls();resetEvaluation();
  try{const data=await api('/conversations/'+encodeURIComponent(run.chatId)+'/runs/'+encodeURIComponent(run.runId)+'/evaluation');if(current!==generation||inspectedRun!==run)return;
    if(data.replay_mode!=='RECORDED_EVENTS_ONLY'||!Array.isArray(data.timeline))throw new Error();
    evaluationRows=data.timeline;$('v3-evaluation').hidden=false;$('v3-evaluation-json').textContent=JSON.stringify(data.metrics,null,2);const pos=$('v3-replay-position');pos.max=String(Math.max(0,evaluationRows.length-1));pos.value='0';pos.disabled=evaluationRows.length===0;showReplayEvent();
  }catch{if(current===generation)$('v3-trace-feedback').textContent='Evaluation unavailable.';}finally{exporting=false;setControls();}
});

memoryRefresh.addEventListener('click',()=>void loadMemory());
memoryPanel.addEventListener('toggle',()=>{if(memoryPanel.open)void loadMemory();});
// Only the selected demo alias crosses the login boundary. The simulator owns credentials.
const profileDialog = $('v3-profiles'), profileSelect = $('v3-profile-users');
let profileName = null, defaultProfile = null, exitLogin;
async function loadProfiles() {
  const data = await api('/demo-session');
  if (!data.active || (profileName && data.active !== profileName)) clearSelection();
  profileName = data.active;
  defaultProfile = data.default;
  profileSelect.replaceChildren();
  const button = $('v3-profile');
  button.hidden = !profileName;
  for (const user of data.users) {
    const option = document.createElement('option');
    option.value = user.username;
    option.textContent = user.display_name;
    option.dataset.mobile = user.masked_mobile;
    option.dataset.national = user.masked_national_code;
    profileSelect.append(option);
  }
  if (!profileName) return;
  profileSelect.value = profileName;
  const display = profileSelect.selectedOptions[0].textContent;
  button.textContent = display;
  button.dataset.initial = display.trim().charAt(0);
  $('v3-welcome').textContent = 'سلام ' + display + '، از کجا شروع کنیم؟';
}
function previewProfile() {
  const option = profileSelect.selectedOptions[0];
  $('v3-profile-mobile').textContent = option.dataset.mobile;
  $('v3-profile-national').textContent = option.dataset.national;
  $('v3-profile-username').textContent = option.value;
  $('v3-profile-error').textContent = '';
}
profileSelect.addEventListener('change', previewProfile);
function chooseProfile(firstVisit) {
  exitLogin ??= createLoginMotion(profileDialog);
  profileSelect.value = profileName || defaultProfile;
  previewProfile();
  $('v3-profiles-title').textContent = firstVisit ? 'ورود به دستیار بانکی امید' : 'تغییر کاربر آزمایشی';
  $('v3-continue').textContent = firstVisit ? 'ورود به شبیه‌ساز' : 'ادامه';
  $('v3-profiles-close').hidden = firstVisit;
  profileDialog.showModal();
  profileDialog.scrollTop = 0;
}
function leaveWorkspace() {
  sessionReady = false;
  document.querySelector('.workspace').hidden = true;
  clearSelection();
  location.reload();
}
$('v3-logout').addEventListener('click', async () => {
  if (!window.confirm('از حساب آزمایشی خارج می‌شوید؟') || workspacePages?.close() === false) return;
  busy = true;
  setControls();
  try {
    await api('/demo-logout', json('POST', {}));
    leaveWorkspace();
  } catch {
    busy = false;
    setControls();
    historyStatus.textContent = 'خروج تأیید نشد. دوباره تلاش کنید.';
  }
});
$('v3-profile').addEventListener('click', () => chooseProfile(false));
$('v3-profiles-close').addEventListener('click', () => profileDialog.close());
profileDialog.addEventListener('cancel', event => {
  if ($('v3-profiles-close').hidden || profileSelect.disabled) event.preventDefault();
});
$('v3-select-profile').addEventListener('submit', async event => {
  event.preventDefault();
  if (profileSelect.disabled) return;
  if (profileSelect.value === profileName) {
    profileDialog.close();
    return;
  }
  const firstVisit = $('v3-profiles-close').hidden;
  if (!firstVisit && workspacePages?.close() === false) return;
  if (!firstVisit && (busy || runPending || semanticBusy || exporting)) {
    $('v3-profile-error').textContent = 'تا پایان پردازش صبر کنید.';
    return;
  }
  profileSelect.disabled = $('v3-continue').disabled = $('v3-profiles-close').disabled = true;
  $('v3-continue').setAttribute('aria-busy', 'true');
  $('v3-continue').textContent = 'در حال ورود…';
  $('v3-profile-error').textContent = '';
  try {
    const username = profileSelect.value;
    await api(firstVisit ? '/demo-login' : '/demo-users/switch', json('POST', {username}));
    await exitLogin();
    leaveWorkspace();
  } catch {
    $('v3-continue').removeAttribute('aria-busy');
    if (firstVisit) {
      $('v3-profile-error').textContent = 'ورود به شبیه‌ساز تأیید نشد. دوباره تلاش کنید.';
      profileSelect.disabled = $('v3-continue').disabled = $('v3-profiles-close').disabled = false;
      $('v3-continue').textContent = 'ورود به شبیه‌ساز';
      return;
    }
    $('v3-profile-error').textContent = 'تغییر کاربر تأیید نشد. برای بررسی کاربر فعلی صفحه را تازه کنید.';
    // An interrupted response can still have changed the session cookie.
    $('v3-profiles-close').hidden = true;
    $('v3-continue').disabled = false;
    $('v3-continue').textContent = 'تازه کردن صفحه';
    $('v3-continue').type = 'button';
    $('v3-continue').addEventListener('click', () => location.reload(), {once:true});
  }
});
// Recheck an open tab after a service restart or a session change in another tab.
async function checkSession() {
  if (!omidBank || !sessionReady || document.hidden || profileDialog.open) return;
  const previous = profileName;
  try {
    const state = await api('/demo-session');
    if (sessionReady && profileName === previous && state.active !== previous) leaveWorkspace();
  } catch { /* A temporary connection failure does not establish logout. */ }
}
document.addEventListener('visibilitychange', checkSession);
window.addEventListener('pageshow', event => { if (event.persisted) void checkSession(); });
setInterval(checkSession, 30000);
workspacePages = window.setupBankWorkspace?.({
  api, studio: window.setupAgentStudio({api, json}), goHome,
  state: () => ({
    ready: sessionReady && storageReady, banking: bankingReady, financial: financialReady,
    profile: omidBank && profileName ? Array.from(profileSelect.options).find(item => item.value === profileName) : null,
    active, chats: conversations, hasMore: Boolean(nextCursor)
  }),
  closeDrawer: () => { if (compact.matches) closePanels(); },
  moreChats: () => loadChats(true), financialPath: finPath,
  validOperation: validFin, operationSummary: financialSummary, statuses: finStatuses
});
refreshButton.addEventListener('click', refreshHealth);
refreshHealth();
