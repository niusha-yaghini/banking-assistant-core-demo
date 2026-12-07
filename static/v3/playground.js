'use strict';

// Only the foundation health endpoint is available. Never call V2 or a model.
const statusNode = document.getElementById('v3-status');
const environmentNode = document.getElementById('v3-environment');
const feedbackNode = document.getElementById('v3-feedback');
const refreshButton = document.getElementById('v3-refresh');

const messages = Object.freeze({
  foundation_ready: 'زیرساخت نسخه سوم آماده است. مرحله بعد، ذخیره‌سازی پایدار مکالمات است.',
  disabled: 'برای فعال کردن نسخه سوم، NIUSHA_V3_ENABLED=true را به فایل .env اضافه و سرور را مجدداً راه‌اندازی کن.',
  invalid_configuration: 'تنظیمات V3 معتبر نیست. متغیرهای NIUSHA_V3_* را بررسی کن.',
  not_started: 'زیرساخت نسخه سوم هنوز راه‌اندازی نشده است.'
});

async function refreshHealth() {
  refreshButton.disabled = true;
  statusNode.textContent = 'Checking…';
  try {
    const response = await fetch('/api/v3/health', {cache: 'no-store', credentials: 'same-origin'});
    if (response.status !== 200 && response.status !== 503) throw new Error('Health unavailable');
    const data = await response.json();
    if (data.assistant_version !== 'v3' || data.milestone !== 'M01' ||
        !Object.hasOwn(messages, data.status)) throw new Error('Invalid health response');
    statusNode.textContent = data.status;
    environmentNode.textContent = data.environment === 'MOCK' ? 'MOCK' : '—';
    feedbackNode.textContent = messages[data.status];
  } catch {
    statusNode.textContent = 'unavailable';
    environmentNode.textContent = '—';
    feedbackNode.textContent = 'دریافت وضعیت زیرساخت ممکن نیست. اتصال به سرور و آدرس Playground را بررسی کن.';
  } finally {
    refreshButton.disabled = false;
  }
}

refreshButton.addEventListener('click', refreshHealth);
refreshHealth();
