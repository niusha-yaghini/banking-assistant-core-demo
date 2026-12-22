// User preferences only. The server builds and authorizes every turn's registry.
window.setupAgentStudio = function setupAgentStudio({api, json}) {
  const get = name => document.getElementById('studio-' + name);
  const dialog = document.getElementById('v3-studio');
  const nav = get('nav'), body = get('body'), status = get('status');
  const save = get('save'), reload = get('reload'), reset = get('reset');
  const sections = {
    catalog: 'کاتالوگ مدل', tools: 'ابزارها', workflows: 'گردش‌کارها',
    financial: 'عملیات مالی', memory: 'حافظه', behavior: 'رفتار دستیار'
  };
  const number = n => n.toLocaleString('fa-IR');
  let view, draft, section, loading = false, serial = 0;
  const entries = key => view.catalog.filter(item => item.group === key);
  const changed = () => draft && JSON.stringify(draft) !== JSON.stringify(view.preferences);
  const partial = () => ['on_demand_retrieval', 'pre_retrieval'].includes(draft.retrieval_mode);

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function button(text, action, className) {
    const node = element('button', text, className);
    node.type = 'button';
    node.addEventListener('click', action);
    return node;
  }
  function toggle(title, value, action) {
    const input = element('input', null, 'studio-toggle');
    input.type = 'checkbox';
    input.setAttribute('role', 'switch');
    input.setAttribute('aria-label', title);
    input.checked = value;
    input.addEventListener('change', () => action(input.checked));
    return input;
  }
  function blocked() {
    const off = new Set(draft.disabled);
    let previous;
    do {
      previous = off.size;
      for (const item of view.catalog) {
        if (item.requires.some(n => off.has(n))) off.add(item.name);
      }
    } while (previous !== off.size);
    return off;
  }
  function counts() {
    const off = blocked();
    const count = list => number(list.filter(item => !off.has(item.name)).length) + ' از ' + number(list.length);
    get('total').textContent = count(view.catalog) + ' فعال';
    for (const node of nav.querySelectorAll('[data-group]')) {
      node.textContent = count(entries(node.dataset.group));
    }
    save.disabled = !changed() || loading || !reload.hidden;
  }
  function update() {
    counts();
    if (reload.hidden) status.textContent = changed() ? 'تغییرات ذخیره نشده' : '';
  }
  function modeEditor() {
    body.append(element('h3', 'مدل در شروع هر پیام چه ابزارهایی ببیند؟'));
    const modes = [
      ['default', 'پیش‌فرض سیستم', view.default_mode === 'hybrid' ? 'Workflow First' : 'Full',
        view.default_mode === 'hybrid' ? 'گردش‌کارهای اصلی از ابتدا در دسترس‌اند. مدل بقیهٔ ابزارها را در صورت نیاز می‌گیرد.' : 'مدل با کاتالوگ پیش‌فرض سرور شروع می‌کند.'],
      ['full_catalog', 'کاتالوگ کامل', 'Full Catalog', 'تعریف فشردهٔ همهٔ ابزارهای فعال از ابتدا ارسال می‌شود. به فضای ورودی بیشتری نیاز دارد.'],
      ['on_demand_retrieval', 'دریافت درخواستی', 'On-demand Retrieval', 'مدل با ابزار کشف و موارد ثابت شروع می‌کند و خودش ابزارهای لازم را درخواست می‌کند.'],
      ['pre_retrieval', 'انتخاب اولیه', 'Pre-retrieval', 'ابزارهای مرتبط با متن پیام در کنار موارد ثابت ارسال می‌شوند. امکان کشف ابزارهای بیشتر هم هست.']
    ];
    const grid = element('div', null, 'studio-modes');
    const options = element('div', null, 'studio-options');
    function details() {
      options.replaceChildren();
      if (draft.retrieval_mode === 'pre_retrieval') {
        const label = element('label', 'حداکثر ابزارهای پیشنهادی');
        const select = element('select');
        for (let i = 1; i <= 16; i++) select.add(new Option(number(i), i));
        select.value = draft.top_k;
        select.addEventListener('change', () => { draft.top_k = Number(select.value); update(); });
        label.append(select);
        options.append(label);
      }
      if (partial()) {
        options.append(element('p', 'برای اینکه یک ابزار همیشه از ابتدا در اختیار مدل باشد، در بخش مربوط به آن ستاره را بزنید.'));
      } else if (draft.retrieval_mode === 'full_catalog') {
        options.append(element('p', 'اگر کاتالوگ و متن پیام در پنجرهٔ مدل جا نشوند، اجرا متوقف می‌شود. برای کاهش حجم، ابزارهای غیرضروری را خاموش کنید.'));
      }
    }
    for (const [key, title, english, description] of modes) {
      const card = element('label');
      const radio = element('input');
      radio.type = 'radio';
      radio.name = 'retrieval-mode';
      radio.value = key;
      radio.checked = draft.retrieval_mode === key;
      radio.addEventListener('change', () => { draft.retrieval_mode = key; details(); update(); });
      card.append(radio, element('strong', title), element('bdi', english), element('p', description));
      grid.append(card);
    }
    body.append(grid, options);
    details();
  }
  function behaviorEditor() {
    body.append(element('h3', 'پردازش پیام و پاسخ'));
    const profile = element('label', null, 'studio-row studio-profile');
    const selector = element('select');
    const profiles = {
      default: 'پیش‌فرض سرور', chronological_adaptive: 'به ترتیب زمان',
      state_first: 'تاریخچهٔ کوتاه', goal_first: 'پیام‌های مرتبط', minimal: 'حداقلی'
    };
    for (const [value, label] of Object.entries(profiles)) selector.add(new Option(label, value));
    selector.value = draft.context_profile;
    selector.disabled = !draft.history_enabled;
    selector.addEventListener('change', () => { draft.context_profile = selector.value; update(); });
    profile.append(element('span', 'انتخاب پیام‌های قبلی'), selector);
    for (const [key, title, detail, available] of [
      ['history_enabled', 'تاریخچهٔ پیام‌ها', 'پیام‌های قبلی همین گفت‌وگو همراه درخواست ارسال شوند. ابزارهای حافظه تنظیم جداگانه دارند.', true],
      ['narration_enabled', 'توضیح تکمیلی مدل', 'برای نتایج واجد شرایط، مدل توضیح کوتاهی به پاسخ اضافه کند.', view.narration_available],
      ['fast_path_enabled', 'تشخیص سریع انتخاب‌ها', 'انتخاب متنی ساده در فرم مالی بدون فراخوانی مدل بررسی شود. در صورت غیرفعال بودن گردش‌کار مالی، این مسیر محدود می‌شود.', view.fast_path_available]
    ]) {
      const row = element('label', null, 'studio-row');
      const text = element('span', title);
      text.append(element('small', available ? detail : 'در پیکربندی سرور غیرفعال است.'));
      const control = toggle(title, available && draft[key], on => { draft[key] = on;
        if (key === 'history_enabled') selector.disabled = !on;
        update(); });
      control.disabled = !available;
      row.append(text, control);
      body.append(row);
      if (key === 'history_enabled') body.append(profile);
    }
  }
  function groupEditor() {
    const items = entries(section);
    const tips = {
      tools: 'خاموش کردن هر ابزار، گردش‌کارهای وابسته به آن را هم غیرفعال می‌کند.',
      workflows: 'این گردش‌کارها داده‌های بانکی را می‌خوانند و نتیجه را آمادهٔ نمایش می‌کنند.',
      financial: 'این گزینه‌ها فقط آماده‌سازی توسط دستیار را کنترل می‌کنند. تأیید نهایی و فرم‌های بانکی مستقل‌اند.',
      memory: 'این ابزارها فقط به همین گفت‌وگو دسترسی دارند. خاموش کردن آن‌ها سابقه را پاک نمی‌کند.'
    };
    body.append(element('h3', sections[section]), element('p', tips[section]));
    const toolbar = element('div', null, 'studio-toolbar');
    const search = element('input');
    search.type = 'search';
    search.placeholder = 'جست‌وجوی نام فارسی یا انگلیسی';
    search.setAttribute('aria-label', 'جست‌وجو در ' + sections[section]);
    const list = element('div');
    const rows = new Map();
    const shown = () => items.filter(item => !rows.get(item.name).row.hidden);
    function activate(items, enabled) {
      const disabled = new Set(draft.disabled);
      for (const item of items) {
        if (enabled) disabled.delete(item.name);
        else disabled.add(item.name);
      }
      draft.disabled = [...disabled].sort();
      const off = blocked();
      draft.pinned = draft.pinned.filter(n => !off.has(n));
      refresh();
    }
    const allOn = button('فعال‌سازی همه', () => activate(shown(), true));
    const allOff = button('خاموش کردن همه', () => activate(shown(), false));
    toolbar.append(search, allOn, allOff);
    const empty = element('p', 'نتیجه‌ای پیدا نشد.', 'studio-empty');
    body.append(toolbar, list, empty);
    function refresh() {
      const off = blocked();
      for (const item of items) {
        const {row, input, reason, pin} = rows.get(item.name);
        const missing = item.requires.filter(n => off.has(n));
        input.checked = !off.has(item.name);
        input.disabled = missing.length > 0;
        reason.hidden = !missing.length;
        reason.textContent = 'نیازمند ' + missing.map(n => view.catalog.find(c => c.name === n)?.title || n).join('، ');
        row.hidden = ![item.name, item.title].join(' ').toLowerCase().includes(search.value.trim().toLowerCase());
        pin.disabled = !input.checked;
        const pinned = draft.pinned.includes(item.name);
        pin.setAttribute('aria-pressed', pinned);
        pin.textContent = pinned ? '★' : '☆';
      }
      const visible = shown();
      empty.hidden = visible.length > 0;
      allOn.disabled = !visible.some(i => draft.disabled.includes(i.name));
      allOff.disabled = !visible.some(i => !off.has(i.name));
      allOn.textContent = search.value ? 'فعال‌سازی نتایج' : 'فعال‌سازی همه';
      allOff.textContent = search.value ? 'خاموش کردن نتایج' : 'خاموش کردن همه';
      update();
    }
    for (const item of items) {
      const row = element('div', null, 'studio-row');
      const label = element('label', item.title);
      const code = element('code', item.name);
      code.dir = 'ltr';
      const reason = element('small', null, 'studio-reason');
      label.append(code, reason);
      const pin = button('', () => {
        draft.pinned = draft.pinned.includes(item.name) ? draft.pinned.filter(n => n !== item.name) : [...draft.pinned, item.name].sort();
        refresh();
      }, 'studio-pin');
      pin.title = 'نمایش ثابت در ورودی مدل';
      pin.setAttribute('aria-label', pin.title + '، ' + item.title);
      pin.hidden = !partial();
      const input = toggle(item.title, true, on => activate([item], on));
      input.id = 'studio-tool-' + item.name;
      label.htmlFor = input.id;
      row.append(label, pin, input);
      rows.set(item.name, {row, input, reason, pin});
      list.append(row);
    }
    search.addEventListener('input', refresh);
    refresh();
  }
  function select(key) {
    section = key;
    for (const tab of nav.children) tab.setAttribute('aria-pressed', tab.dataset.section === key);
    body.replaceChildren();
    if (key === 'catalog') modeEditor();
    else if (key === 'behavior') behaviorEditor();
    else groupEditor();
    body.scrollTop = 0;
    update();
  }
  async function request(write) {
    const ticket = ++serial;
    loading = true;
    reset.disabled = save.disabled = true;
    nav.inert = body.inert = true;
    status.textContent = write ? 'در حال ذخیره…' : 'دریافت تنظیمات…';
    reload.hidden = true;
    try {
      const options = write ? json('PUT', {revision: view.revision, scope: view.scope, preferences: draft}) : {};
      const result = await api('/agent-settings', options);
      if (!dialog.open || serial !== ticket) return;
      view = result;
      draft = structuredClone(view.preferences);
      nav.replaceChildren();
      for (const [key, title] of Object.entries(sections)) {
        if (!entries(key).length && !['catalog', 'behavior'].includes(key)) continue;
        const tab = button(title, () => select(key));
        tab.dataset.section = key;
        if (entries(key).length) {
          const badge = element('small');
          badge.dataset.group = key;
          tab.append(badge);
        }
        nav.append(tab);
      }
      select(write ? section : 'catalog');
      status.textContent = write ? 'تنظیمات ذخیره شد' : '';
    } catch (error) {
      if (serial !== ticket) return;
      status.textContent = error.status === 409 ? 'تنظیمات یا حساب تغییر کرده است.' : 'ارتباط با تنظیمات ناموفق بود.';
      reload.hidden = false;
    } finally {
      if (serial === ticket) {
        nav.inert = body.inert = loading = false;
        reset.disabled = !view || !reload.hidden;
        if (view) counts();
      }
    }
  }
  document.getElementById('v3-agent-settings').addEventListener('click', () => {
    view = draft = null;
    nav.replaceChildren();
    body.replaceChildren();
    get('total').textContent = '';
    dialog.showModal();
    request(false);
  });
  function mayClose() {
    return !(loading && view) && (!changed() || window.confirm('تغییرات ذخیره نشده‌اند. از تنظیمات خارج می‌شوید؟'));
  }
  dialog.addEventListener('cancel', event => { if (!mayClose()) event.preventDefault(); });
  get('close').addEventListener('click', () => { if (mayClose()) dialog.close(); });
  reload.addEventListener('click', () => request(false));
  save.addEventListener('click', () => request(true));
  reset.addEventListener('click', () => {
    draft = structuredClone(view.defaults);
    select('catalog');
  });
};
