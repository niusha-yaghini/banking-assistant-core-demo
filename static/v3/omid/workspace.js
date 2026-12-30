'use strict';

// The chat stays mounted. Switching pages must not submit or replay a turn.
window.setupBankWorkspace = function ({api, studio, state, goHome, closeDrawer, moreChats,
                                        financialPath, validOperation, operationSummary, statuses}) {
  const get = id => document.getElementById('v3-' + id);
  const menu = get('bank-nav'), pages = get('pages'), content = get('page-content');
  const back = get('pages-return'), panel = document.querySelector('.conversation');
  let current = '', request;

  function node(tag, text, css) {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (css) element.className = css;
    return element;
  }
  function action(text, callback) {
    const button = node('button', text);
    button.type = 'button';
    button.addEventListener('click', callback);
    return button;
  }
  function sync() {
    const s = state();
    menu.hidden = !s.ready;
    const home = !get('empty').hidden;
    const selected = current || (home ? 'bank' : '');
    for (const item of menu.children) {
      const key = item.dataset.page;
      if (selected === key) item.setAttribute('aria-current', 'page');
      else item.removeAttribute('aria-current');
      if (key === 'contacts' || key === 'bank') item.disabled = !s.banking;
      if (key === 'operations') item.disabled = !s.financial;
    }
    back.textContent = home ? 'بازگشت به نمای بانکی' : 'بازگشت به گفت‌وگو';
    if (current === 'account') {
      get('appearance').textContent = get('theme').title;
      for (const button of content.querySelectorAll('[data-control]')) {
        button.disabled = get(button.dataset.control).disabled;
      }
    }
  }
  function close(force = false) {
    if (!current) return true;
    if (current === 'studio' && !studio.close(force)) return false;
    request?.abort();
    request = undefined;
    current = '';
    pages.hidden = back.hidden = content.hidden = true;
    panel.removeAttribute('data-page');
    content.replaceChildren();
    sync();
    return true;
  }
  function leave() {
    const source = menu.querySelector('[aria-current="page"]');
    if (close()) (get('sidebar').hidden ? get('menu') : source)?.focus();
  }
  function heading(title, description) {
    const head = node('header');
    const name = node('h2', title);
    name.id = 'v3-page-title';
    head.append(name, node('p', description));
    content.append(head);
  }
  function note(parent, message) {
    const item = node('p', message, 'workspace-note');
    item.setAttribute('role', 'status');
    parent.replaceChildren(item);
  }
  function account() {
    heading('تنظیمات حساب', 'حساب آزمایشی و ظاهر دستیار را مدیریت کنید.');
    const {profile} = state();
    const card = node('section', null, 'workspace-card');
    card.append(node('h3', profile?.textContent || 'کاربر آزمایشی نیوشا'));
    if (profile) {
      const details = node('dl');
      for (const [title, value] of [['نام کاربری', profile.value], ['شماره همراه', profile.dataset.mobile],
                                    ['کد ملی آزمایشی', profile.dataset.national]]) {
        const field = node('dd', value);
        field.dir = 'ltr';
        details.append(node('dt', title), field);
      }
      card.append(details);
      const actions = node('div', null, 'workspace-actions');
      for (const [key, label] of [['profile','تغییر کاربر آزمایشی'], ['logout','خروج از حساب']]) {
        const button = action(label, () => get(key).click());
        button.dataset.control = key;
        actions.append(button);
      }
      card.append(actions);
    }
    const appearance = node('section', null, 'workspace-card workspace-actions');
    const theme = action(get('theme').title, () => get('theme').click());
    theme.id = 'v3-appearance';
    appearance.append(node('h3', 'پوستهٔ دستیار'), theme);
    content.append(card, appearance);
  }
  function contacts(data, target) {
    const directory = data.saved_destinations;
    if (data.synthetic !== true || !directory || directory.availability === 'UNAVAILABLE') {
      note(target, 'سرویس بانکی فعلی فهرست مخاطبان را ارائه نمی‌کند.');
      return;
    }
    if (!directory.items.length) {
      note(target, 'هنوز مقصدی برای این حساب ذخیره نشده است.');
      return;
    }
    const search = node('input');
    search.type = 'search';
    search.placeholder = 'جست‌وجو در نام مخاطب یا مقصد';
    search.setAttribute('aria-label', search.placeholder);
    const list = node('div', null, 'workspace-list');
    function filter() {
      list.replaceChildren();
      const term = search.value.trim().toLowerCase();
      const kinds = {SYNTHETIC_ACCOUNT:'حساب', SYNTHETIC_CARD:'کارت', SYNTHETIC_IBAN:'شبا'};
      for (const item of directory.items) {
        if (!(item.recipient + ' ' + item.alias).toLowerCase().includes(term)) continue;
        const row = node('div', null, 'workspace-card contact-row');
        const name = node('div');
        name.append(node('strong', item.recipient), node('small', item.alias));
        const mask = node('bdi', '•••• ' + item.masked_reference.slice(-2));
        mask.dir = 'ltr';
        row.append(name, node('span', kinds[item.kind] || 'مقصد'), mask);
        list.append(row);
      }
      if (!list.children.length) note(list, 'مخاطبی با این نام پیدا نشد.');
    }
    search.addEventListener('input', filter);
    target.replaceChildren(search, list);
    filter();
  }
  function history(data, target) {
    if (!Array.isArray(data.items) || !data.items.every(validOperation)) throw new Error('Invalid operation list');
    if (!data.items.length) {
      note(target, 'برای این گفت‌وگو هنوز عملیاتی ثبت نشده است.');
      return;
    }
    const select = node('select');
    select.setAttribute('aria-label', 'وضعیت عملیات');
    select.add(new Option('همهٔ وضعیت‌ها', ''));
    for (const key of new Set(data.items.map(op => op.status))) select.add(new Option(statuses[key], key));
    const list = node('div', null, 'workspace-list');
    const filter = () => {
      const visible = data.items.filter(op => !select.value || select.value === op.status);
      list.replaceChildren(...visible.map(operationSummary));
    };
    select.addEventListener('change', filter);
    target.replaceChildren(select, list);
    filter();
  }
  function showBankData(operations) {
    heading(operations ? 'تاریخچه عملیات' : 'مخاطبان بانکی', operations
      ? 'تا ۱۰۰ عملیات ثبت‌شده در گفت‌وگوی انتخابی، شامل پیش‌نویس‌ها و رسیدها'
      : 'مقصدهای ذخیره‌شده برای همین حساب');
    const target = node('div', null, 'workspace-results');
    const controls = node('div', null, 'workspace-actions');
    const picker = node('select');
    picker.setAttribute('aria-label', 'گفت‌وگوی مربوط به عملیات');
    const chats = [];
    function populate() {
      const s = state();
      for (const chat of [s.active, ...s.chats]) {
        if (!chat || chats.some(c => c.conversation_id === chat.conversation_id)) continue;
        chats.push(chat);
        picker.add(new Option(chat.title, String(chats.length - 1)));
      }
      more.hidden = !s.hasMore;
    }
    const more = action('گفت‌وگوهای بیشتر', async () => {
      more.disabled = true;
      try { await moreChats(); populate(); }
      catch { more.textContent = 'تلاش مجدد'; }
      finally { more.disabled = false; }
    });
    async function load() {
      const id = chats[Number(picker.value)]?.conversation_id;
      if (!id) {
        note(target, 'ابتدا از نمای بانکی یک گفت‌وگو بسازید.');
        return;
      }
      request?.abort();
      const controller = new AbortController();
      request = controller;
      note(target, 'در حال دریافت اطلاعات…');
      try {
        const path = operations ? financialPath(id) : '/conversations/' + encodeURIComponent(id) + '/mock-banking';
        const data = await api(path, {signal:controller.signal});
        if (controller !== request) return;
        if (operations) history(data, target);
        else contacts(data, target);
      } catch {
        if (controller === request) note(target, 'اطلاعات در دسترس نیست. دوباره تلاش کنید.');
      }
    }
    populate();
    if (chats.length) {
      if (operations) controls.append(picker, more);
      controls.append(action('به‌روزرسانی', load));
      content.append(controls);
    }
    content.append(target);
    picker.addEventListener('change', load);
    load();
  }
  function open(key) {
    closeDrawer();
    if (current === key || !close()) return;
    if (key === 'bank') {
      if (get('empty').hidden) goHome();
      else get('empty').scrollTop = 0;
      return;
    }
    current = key;
    panel.dataset.page = key;
    pages.hidden = back.hidden = false;
    content.hidden = key === 'studio';
    if (key === 'studio') studio.open();
    else if (key === 'account') account();
    else showBankData(key === 'operations');
    content.scrollTop = 0;
    sync();
    back.focus({preventScroll:true});
  }
  menu.addEventListener('click', event => {
    const button = event.target.closest('button[data-page]');
    if (button && !button.disabled) open(button.dataset.page);
  });
  back.addEventListener('click', leave);
  document.getElementById('studio-close').addEventListener('click', leave);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && current && !document.querySelector('dialog[open]') && !panel.inert) leave();
  }, true);
  return {sync, close};
};
