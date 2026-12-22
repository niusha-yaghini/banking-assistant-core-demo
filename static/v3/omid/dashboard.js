'use strict';

// Present a single scoped V3 snapshot. No account identifiers, model calls or
// bank credentials are placed in HTML, storage or the quick-action prompts.
function createDashboard({formatDate, refresh}) {
  const get = id => document.getElementById('v3-' + id);
  const hero = get('balance'), tabs = get('accounts'), privacy = get('privacy');
  const dialog = get('overview-dialog'), detail = get('overview-content');
  const recent = get('transactions'), next = get('next-card');
  const load = get('load-accounts'), actions = get('account-actions');
  const colors = ['blue', 'black', 'red'];
  let entries = [], transactions = [], coverage = '', selected = 0;
  let concealed = false;
  const summary = get('bank-summary'), rows = get('bank-rows'), groups = get('bank-tabs');
  let data, tab = 'accounts', expanded = false;
  const text = (tag, value) => {
    const node = document.createElement(tag);
    node.textContent = value;
    return node;
  };
  function money(amount, sign = '') {
    if (concealed) return '••••••';
    if (!Number.isSafeInteger(amount) || amount < 0) return 'نامشخص';
    return sign + amount.toLocaleString('fa-IR') + ' ریال';
  }
  function mask(card) {
    // The contract supplies only two public trailing digits.
    const suffix = /^SYN-\*{4}-([0-9]{2})$/.exec(card?.masked_reference)?.[1];
    return suffix ? '•••• ' + suffix.replace(/\d/g, d => '۰۱۲۳۴۵۶۷۸۹'[d]) : '';
  }
  function transactionRow(tx) {
    const credit = tx.direction === 'CREDIT';
    const row = document.createElement('div');
    row.className = 'activity-row ' + (credit ? 'credit' : 'debit');
    const arrow = text('span', credit ? '↙' : '↗');
    arrow.setAttribute('aria-hidden', 'true');
    const description = document.createElement('div');
    description.append(text('span', credit ? 'واریز' : 'برداشت'), text('time', formatDate(tx.date)));
    const amount = text('bdi', money(tx.amount_rial, credit ? '+' : '−'));
    row.append(arrow, description, amount);
    return row;
  }
  function renderActivity(rows) {
    const latest = rows[0];
    get('last-activity').textContent = latest
      ? 'آخرین تراکنش در نمونه · ' + formatDate(latest.date)
      : '';
    recent.replaceChildren(...rows.slice(0, 3).map(transactionRow));
    if (!latest) recent.append(text('p', 'فعالیتی برای نمایش نیست.'));
    get('coverage').textContent = coverage;
  }
  function showRows() {
    rows.replaceChildren();
    for (const button of groups.children) {
      button.setAttribute('aria-pressed', String(button.dataset.bankTab === tab));
    }
    const result = data?.[tab];
    if (!result || result.currency !== 'IRR') {
      rows.append(text('p', 'اطلاعات این بخش در دسترس نیست.'));
      return;
    }
    if (!result.items.length) {
      rows.append(text('p', 'موردی برای نمایش وجود ندارد.'));
      return;
    }
    const items = expanded ? result.items : result.items.slice(0, 3);
    for (const item of items) {
      const account = tab === 'accounts';
      const row = document.createElement(account ? 'button' : 'div');
      const info = document.createElement('span');
      row.className = 'bank-data-row';
      if (account) {
        const current = entries[selected].account.account_id === item.account_id;
        row.type = 'button';
        row.setAttribute('aria-pressed', String(current));
        const linked = data.cards?.items.filter(c => c.account_id === item.account_id) || [];
        const status = item.status === 'ACTIVE' ? 'فعال' : 'غیرفعال';
        info.append(text('b', item.alias), text('small', status + (linked.length ? ' · ' + linked.length.toLocaleString('fa-IR') + ' کارت' : '')));
        row.addEventListener('click', () => {
          const index = entries.findIndex(entry => entry.account.account_id === item.account_id);
          if (index !== -1) showAccount(index);
          hero.scrollIntoView({block:'nearest'});
        });
      } else if (tab === 'loans') {
        info.append(text('b', item.alias), text('small', 'ماندهٔ بدهی'));
      } else {
        const loan = data.loans?.items.find(l => l.loan_id === item.loan_id);
        const status = {PAID:'پرداخت‌شده', OVERDUE:'معوق', UNPAID:'پرداخت‌نشده'}[item.status];
        const due = item.due_date ? formatDate(item.due_date) : 'سررسید نامشخص';
        info.append(text('b', loan?.alias || 'قسط'), text('small', status + ' · ' + due));
      }
      const amount = account ? item.balance_rial : tab === 'loans' ? item.remaining_debt_rial : item.amount_rial;
      row.append(info, text('bdi', money(amount)));
      rows.append(row);
    }
    if (result.items.length > 3) {
      const button = text('button', expanded ? 'نمایش کمتر' : 'نمایش همه (' + result.items.length.toLocaleString('fa-IR') + ')');
      button.className = 'bank-data-more';
      button.type = 'button';
      button.setAttribute('aria-expanded', String(expanded));
      button.addEventListener('click', () => {
        expanded = !expanded;
        showRows();
        if (!expanded) groups.scrollIntoView({block:'nearest'});
      });
      rows.append(button);
    }
  }
  groups.addEventListener('click', event => {
    const button = event.target.closest('button[data-bank-tab]');
    if (!button) return;
    tab = button.dataset.bankTab;
    expanded = false;
    showRows();
  });
  function showAccount(index) {
    selected = index;
    const {account, card} = entries[index];
    get('transfer').disabled = !sourceAccount();
    hero.dataset.design = colors[index % colors.length];
    get('card-name').textContent = card?.alias || account.alias;
    get('card-mask').textContent = mask(card);
    get('balance-label').textContent = 'موجودی ' + account.alias +
      (account.status === 'INACTIVE' ? ' · غیرفعال' : '');
    get('balance-value').textContent = money(account.balance_rial);
    for (const [i, button] of Array.from(tabs.children).entries()) {
      button.setAttribute('aria-pressed', String(i === index));
    }
    if (tabs.scrollHeight > tabs.clientHeight) {
      const button = tabs.children[index];
      const top = button.offsetTop - tabs.scrollTop;
      if (top < 0 || top + button.offsetHeight > tabs.clientHeight) tabs.scrollTop = button.offsetTop;
    }
    renderActivity(transactions.filter(tx => tx.account_id === account.account_id));
    showRows();
  }
  function reset() {
    if (dialog.open) dialog.close();
    detail.replaceChildren();
    tabs.replaceChildren();
    recent.replaceChildren();
    hero.hidden = privacy.hidden = actions.hidden = get('recent').hidden = load.hidden = true;
    summary.hidden = true;
    rows.replaceChildren();
    data = undefined;
    expanded = false;
    tab = 'accounts';
    entries = [];
    transactions = [];
    selected = 0;
    coverage = '';
    next.disabled = true;
    hero.dataset.design = 'blue';
    get('card-name').textContent = 'امیدبانک';
    for (const id of ['card-mask','balance-label','balance-value','last-activity','coverage']) {
      get(id).textContent = '';
    }
  }
  function notice(message, action) {
    reset();
    hero.hidden = false;
    get('balance-label').textContent = message;
    load.hidden = !action;
    load.textContent = action || '';
  }
  function render(snapshot, financial) {
    reset();
    const {accounts, cards, transactions: activity} = snapshot.entities;
    if (snapshot.synthetic !== true || accounts?.currency !== 'IRR' || !accounts.items.length) {
      notice('حساب قابل نمایشی پیدا نشد.', 'تلاش دوباره');
      return;
    }
    // Cards share the balance of their linked account. Keep cardless accounts visible too.
    entries = accounts.items.flatMap(account => {
      const linked = (cards?.items || []).filter(card => card.account_id === account.account_id);
      return linked.length ? linked.map(card => ({account, card})) : [{account}];
    });
    if (activity?.currency === 'IRR') {
      transactions = activity.items.filter(tx => ['CREDIT', 'DEBIT'].includes(tx.direction))
        .sort((a, b) => b.date.localeCompare(a.date));
      const range = activity.coverage;
      coverage = range && !range.complete
        ? 'نمونهٔ محدود از ' + formatDate(range.from) + ' تا ' + formatDate(range.to)
        : 'به تاریخ ' + formatDate(activity.as_of);
    } else {
      coverage = 'اطلاعات گردش حساب در دسترس نیست.';
    }
    entries.forEach(({account, card}, index) => {
      const button = text('button', card?.alias || account.alias);
      button.type = 'button';
      button.dataset.design = colors[index % colors.length];
      button.addEventListener('click', () => showAccount(index));
      tabs.append(button);
    });
    next.disabled = entries.length === 1;
    next.setAttribute('aria-label', next.disabled ? 'حساب انتخاب‌شده' : 'حساب یا کارت بعدی');
    hero.hidden = actions.hidden = privacy.hidden = get('recent').hidden = false;
    get('transfer').hidden = !financial;
    get('cards').disabled = !entries.some(entry => entry.card);
    data = snapshot.entities;
    summary.hidden = false;
    showAccount(0);
  }
  function showDialog(title, rows, note) {
    get('overview-title').textContent = title;
    detail.replaceChildren(...rows, text('small', note));
    dialog.showModal();
  }
  get('cards').addEventListener('click', () => {
    const rows = entries.filter(entry => entry.card).map(({card, account}) => {
      const row = document.createElement('div');
      row.className = 'card-row';
      const number = text('bdi', mask(card));
      number.dir = 'ltr';
      row.append(text('b', card.alias), number, text('small',
        account.alias + ' · ' + (card.status === 'ACTIVE' ? 'فعال' : 'غیرفعال')));
      return row;
    });
    showDialog('کارت‌های من', rows, 'فقط دو رقم پایانی کارت نمایش داده می‌شود.');
  });
  get('statement').addEventListener('click', () => {
    const {account} = entries[selected];
    const rows = transactions.filter(tx => tx.account_id === account.account_id).map(transactionRow);
    if (!rows.length) rows.push(text('p', 'فعالیتی برای نمایش نیست.'));
    showDialog('گردش ' + account.alias, rows, coverage);
  });
  next.addEventListener('click', () => showAccount((selected + 1) % entries.length));
  let start;
  // A horizontal swipe on the card must not also activate an action button.
  hero.addEventListener('pointerdown', event => {
    start = event.target.closest('#v3-account-actions, #v3-accounts') ? undefined : event.clientX;
  });
  hero.addEventListener('pointercancel', () => { start = undefined; });
  hero.addEventListener('pointerup', event => {
    const dx = event.clientX - start;
    start = undefined;
    if (entries.length > 1 && Math.abs(dx) > 48) {
      showAccount((selected + Math.sign(dx) + entries.length) % entries.length);
      const suppress = click => { click.preventDefault(); click.stopPropagation(); };
      hero.addEventListener('click', suppress, {once:true, capture:true});
      setTimeout(() => hero.removeEventListener('click', suppress, true), 0);
    }
  });
  privacy.addEventListener('click', () => {
    concealed = !concealed;
    privacy.title = concealed ? 'نمایش مبالغ صفحهٔ اصلی' : 'پنهان کردن مبالغ صفحهٔ اصلی';
    privacy.setAttribute('aria-label', privacy.title);
    privacy.querySelector('use').setAttribute('href', '/static/v3/omid/icons.svg#' + (concealed ? 'eyeOff' : 'eye'));
    detail.replaceChildren();
    showAccount(selected);
  });
  get('refresh-balance').addEventListener('click', refresh);
  load.addEventListener('click', refresh);
  function sourceAccount(){
    const account=entries[selected]?.account;
    return account?.status==='ACTIVE'?account.account_id:null;
  }
  return {reset, notice, render, sourceAccount};
}
