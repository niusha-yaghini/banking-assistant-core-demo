# مرجع چهار API محلی شبیه‌ساز

نشانی پایه: **`http://192.168.250.199:7060`**

این چهار مسیر، امکانات محلی همین بسته برای مشاهدهٔ برنامهٔ اقساط، انتخاب دقیق یک ردیف و بازیابی نتیجهٔ عملیات هستند. آن‌ها در قراردادهای تحویلی بانک تعریف نشده‌اند و به تعداد APIهای مستند بانک اضافه نمی‌شوند. این فصل فقط همین چهار API و هدرهای وابستهٔ آن‌ها را تعریف می‌کند.

| روش | مسیر دقیق | کاربرد |
|---|---|---|
| GET | `/__simulator/v1/capabilities` | دریافت قابلیت‌های پیگیری و معنای تکرار عملیات |
| POST | `/__simulator/v1/operations/status` | استعلام نتیجهٔ یک مرحلهٔ پیگیری‌شده |
| POST | `/__simulator/v1/installments/schedule` | برنامهٔ معتبر سررسید و شناسهٔ محلی اقساط |
| POST | `/__simulator/v1/installments/rows` | تصویر کامل ردیف‌های موجود، حتی وقتی سررسید مشخص نیست |

## ۱. احراز هویت، رمزنگاری و شکل پاسخ

هر چهار مسیر به API Key و نشست بانکی معتبر نیاز دارند. ابتدا دریافت توکن و ورود مشتری انجام شود؛ `BankClient.login_demo("demo1")` یا `login_demo("demo2")` این مراحل را انجام می‌دهد.

| هدر | الزام و مقدار |
|---|---|
| `X-Api-Key` | الزامی؛ کلید تنظیم‌شدهٔ همین استقرار |
| `Authorization` | الزامی؛ `Bearer <accessToken>` حاصل از ورود |
| `X-Bank-National-Code` | اختیاری؛ اگر ارسال شود باید با مالک توکن یکسان باشد. کلاینت بسته آن را می‌فرستد. |
| `Content-Type` | برای سه POST برابر `application/json`؛ کلاینت آن را تنظیم می‌کند. |

در GET قابلیت‌ها، بدنه و پارامتر ورودی تعریف نشده است. پاسخ موفق JSON خوانا است. برای سه POST، ورودی واقعی پس از رمزگشایی، شیء تعریف‌شده در جدول هر API است؛ بدنهٔ روی شبکه فقط این دو کلید را دارد:

```json
{"encryptedKey":"<Base64>","encryptedData":"<Base64>"}
```

کلاینت بسته کلید AES تصادفی ۳۲بایتی می‌سازد، متن UTF-8 مربوط به Base64 آن کلید را با کلید عمومی RSA و PKCS#1 v1.5 رمز می‌کند و JSON درخواست را با AES-GCM رمز می‌کند. چیدمان این استقرار `nonce-tag-ciphertext` است: nonce رمزنگاری ۱۲ بایت، tag برابر ۱۶ بایت و سپس ciphertext؛ کل مجموعه به Base64 معمولی تبدیل می‌شود. در پاسخ همان کلید AES درخواست و nonce رمزنگاری جدید استفاده می‌شود.

پاسخ موفق سه POST همیشه `{"encryptedData":"<Base64>"}` است. **پس از رمزگشایی، خود شیء اطلاعات محلی دریافت می‌شود؛ پوشش `data/statusCode/message/isSuccess` در پاسخ موفق این چهار API وجود ندارد.** خطا ممکن است به‌صورت پوشش خطای خوانای بانک با `isSuccess:false` برگردد. `BankClient.extension(path, payload)` رمزنگاری، رمزگشایی و کنترل HTTP را انجام می‌دهد و خود شیء پاسخ موفق را برمی‌گرداند.

درخواست POST این مسیرها Query ندارد و هدر `X-Sophia-Installment-Guard` برای هیچ‌یک از چهار استعلام مجاز نیست. محافظ فقط روی درخواست پرداخت قسط قرار می‌گیرد. حجم بدنهٔ رمز‌شدهٔ دو استعلام اقساط حداکثر ۸۱۹۲ بایت یا حد کوچک‌تر تنظیم‌شدهٔ سرویس است.

### nonce درخواست و تازگی مشاهده

`request_nonce` یک رشتهٔ تازهٔ ۳۲ تا ۱۲۸ کاراکتری از حروف انگلیسی، ارقام، `_` و `-` است؛ نمونهٔ مناسب `secrets.token_urlsafe(24)` است. این مقدار داخل دادهٔ رمز‌شده قرار می‌گیرد و در پاسخ عیناً بازگردانده می‌شود. با nonce دوازده‌بایتی AES-GCM متفاوت است.

سرور قالب nonce را کنترل و آن را بازتاب می‌دهد؛ فهرست سراسری برای جلوگیری از استفادهٔ دوبارهٔ nonce نگه نمی‌دارد. کلاینت برای هر استعلام nonce تازه بسازد، برابری مقدار برگشتی را بررسی کند و پاسخ منقضی را کنار بگذارد. `observed_at` و `expires_at` ثانیهٔ Unix هستند؛ اعتبار مشاهده برای وضعیت عملیات ۱۵ ثانیه و برای برنامه/ردیف اقساط ۱۲۰ ثانیه است. ساعت کلاینت و سرور باید هماهنگ باشد.

## ۲. GET capabilities

```python
from client.bank_client import BankClient

with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    capabilities = bank.extension("/__simulator/v1/capabilities")
    print(capabilities)
```

| فیلد پاسخ | نوع/مقدار و معنا |
|---|---|
| `schema_version` | رشته؛ `simulator-reconciliation-capabilities-1` |
| `deployment_scope` | رشته؛ `LOCAL_SIMULATOR_ONLY` |
| `status_contract` | رشته؛ `simulator-operation-status-1` |
| `status_lookup_supported` | بولی؛ `true` |
| `duplicate_policy` | رشته؛ `REJECT_TRACKED_PHASE_THEN_LOOKUP`؛ سیاست عمومی رد مرحلهٔ تکراری و سپس استعلام |
| `automatic_effect_retry_supported` | بولی؛ `false`؛ تکرار خودکار عملیات مالی مجاز اعلام نشده است. |
| `retention` | رشته؛ `UNTIL_SIMULATOR_DATABASE_IS_EXPLICITLY_REMOVED`؛ ماندگاری رسیدها وابسته به حفظ پایگاه داده است. |
| `accepted_only_operations` | آرایهٔ شناسهٔ عملیات؛ `issue_gift_card` و `register_investment_redemption`؛ پذیرش درخواست معادل تسویه نیست. |
| `final_outcome_operations` | آرایهٔ شناسهٔ عملیات دارای تفسیر نتیجهٔ نهایی محلی؛ فهرست را از همین پاسخ بخوانید. |
| `unknown_never_means_not_executed` | بولی؛ `true`؛ نتیجهٔ نامعلوم، اثبات اجرا نشدن نیست. |

سیاست تکرار عمومی یک استثنای محدود دارد: **پرداخت قسط دارای محافظ معتبر** با همان سه شناسهٔ پیگیری، همان بدنه و همان محافظ می‌تواند رسید موفق قبلی را بازگرداند. جزئیات در بخش بازیابی آمده است.

## ۳. POST operations/status

نشانی: `http://192.168.250.199:7060/__simulator/v1/operations/status`

### ورودی پس از رمزگشایی

چهار کلید زیر همگی الزامی‌اند و کلید اضافه مجاز نیست. این مقادیر در بدنهٔ استعلام قرار می‌گیرند؛ هدرهای پیگیری برای استعلام لازم نیستند.

| فیلد | نوع و محدودیت |
|---|---|
| `operation_ref` | رشتهٔ ۸ تا ۱۲۸ کاراکتر؛ فقط حروف انگلیسی، ارقام، `_` و `-`؛ شناسهٔ ثابت عملیات در کلاینت |
| `phase_ref` | رشته با الگوی `[A-Z_]{1,32}:[0-9]{1,8}`؛ مثلاً `FINAL:0` |
| `payload_digest` | SHA-256 به‌صورت ۶۴ کاراکتر هگز کوچک؛ همان مقدار ارسال‌شده با درخواست اصلی |
| `request_nonce` | nonce تازه با محدودیت بخش مشترک |

هر رکورد به مالک توکن، `operation_ref` و `phase_ref` مقید است. اگر رکورد وجود داشته باشد ولی `payload_digest` متفاوت باشد، پاسخ 409 است. این API اطلاعات عملیات مشتری دیگر را آشکار نمی‌کند.

### فیلدهای پاسخ

| فیلد | نوع و معنا |
|---|---|
| `schema_version` | `simulator-operation-status-1` |
| `deployment_scope` | `LOCAL_SIMULATOR_ONLY` |
| `operation_ref`, `phase_ref`, `payload_digest`, `request_nonce` | رشته؛ بازتاب مقادیر درخواست |
| `found` | بولی؛ آیا رکورد همین مرحله برای همین مشتری پیدا شد؟ |
| `bank_operation` | رشته یا `null`؛ شناسهٔ عملیات مانند `pay_installment` |
| `outcome` | یکی از `SUCCEEDED`, `REJECTED_FINAL`, `PENDING`, `UNKNOWN` |
| `provider_ref` | رشته یا `null`؛ برای پرداخت موفق، شناسهٔ تراکنش |
| `proof_id` | رشته یا `null`؛ شناسهٔ شاهد محلی با پیشوند `sim-evidence-` |
| `record_revision` | عدد صحیح؛ نسخهٔ مشاهده‌شدهٔ رکورد؛ در نبود رکورد صفر |
| `observed_at`, `expires_at` | عدد صحیح؛ زمان مشاهده و پایان اعتبار ۱۵ثانیه‌ای آن |
| `effect_committed` | بولی یا `null`؛ ثبت اثر محلی مرحله؛ به‌تنهایی به معنی پرداخت یا تسویه نیست. |
| `reason_codes` | آرایهٔ رشته؛ علت نتیجه |
| `allocation_evidence` | شیء اختیاری؛ فقط برای پرداخت موفق دارای محافظ قسط که شاهد تخصیص ذخیره شده است. |

| `outcome` | تفسیر عملی |
|---|---|
| `SUCCEEDED` | اثر نهایی طبق شواهد محلی ثبت شده است. برای پرداخت قسط، `provider_ref` و شاهد تخصیص را تطبیق دهید. |
| `REJECTED_FINAL` | مرحلهٔ ثبت‌شده با خطای معتبر رد شده است؛ این رکورد، تأیید موفقیت نیست. |
| `PENDING` | درخواست پذیرفته شده اما نهایی‌شدن نتیجهٔ موردنظر ثابت نشده است. |
| `UNKNOWN` | رکورد موجود نیست یا مرحله/خروجی برای نتیجه‌گیری نهایی کافی نیست. ارسال دوبارهٔ عملیات با شناسهٔ جدید از این نتیجه استنباط نمی‌شود. |

کدهای فعلی علت عبارت‌اند از `PROVIDER_RECORD_NOT_FOUND`، `LOCAL_SIMULATOR_TRANSACTION_REJECTED`، `LOCAL_SIMULATOR_COMMITTED`، `PREPARATION_ONLY_CONTEXT_REQUIRED`، `FINALITY_PROFILE_UNAVAILABLE` و `ACCEPTANCE_IS_NOT_SETTLEMENT`.

`found=false` همراه با `outcome=UNKNOWN` و `effect_committed=null` برمی‌گردد. درخواست مالی ساده‌ای که از ابتدا هدرهای پیگیری نداشته، الزاماً رکوردی در این سامانه ندارد؛ نبود رکورد جای بررسی رسید و گردش حساب را نمی‌گیرد.

### شاهد تخصیص پرداخت قسط

کلیدهای مشترک `allocation_evidence` عبارت‌اند از `schema_version`، `mode`، `loan_number`، `currency`، `amount_irr`، `outstanding_before_irr`، `outstanding_after_irr`، `target_revision_before`، `target_revision_after` و `guard_digest`.

| نسخه | کلیدهای اختصاصی |
|---|---|
| `simulator-installment-allocation-1` / `EXACT_TARGET` | `installment_id`, `sequence`, `due_date`, `calendar`, `schedule_revision_before`, `schedule_revision_after` |
| `simulator-installment-allocation-2` / `EXACT_SNAPSHOT_ROW` | `row_position`, `snapshot_revision_before`, `snapshot_revision_after` |

مبلغ‌ها عدد صحیح ریال‌اند. `guard_digest` برابر `digest(guard)` است. اختلاف ماندهٔ قبل و بعد در این شاهد باید با مبلغ پرداخت مطابقت داشته باشد؛ شاهد، ردیف دقیق دریافت‌کنندهٔ وجه را مشخص می‌کند.

## ۴. POST installments/schedule

این API فقط برنامهٔ **صریح و معتبر** متعلق به مشتری واردشده را برمی‌گرداند. برای تسهیلات ذخیره‌شدهٔ شخص دیگر، مجوز استفاده از این افزونه داده نمی‌شود؛ قابلیت پرداخت عادی تسهیلات دیگران موضوع جداگانه‌ای در API بانک است.

### ورودی پس از رمزگشایی

```json
{"loan_number":"L1004","request_nonce":"<fresh-32-to-128-character-nonce>"}
```

هر دو کلید الزامی‌اند؛ کلید اضافه مجاز نیست. `loan_number` رشتهٔ غیرتهی حداکثر ۱۲۸ کاراکتر و بدون نویسهٔ کنترلی است. شناسه را عیناً از فهرست تسهیلات بگیرید؛ اینجا نام فیلد `loan_number` است، درحالی‌که API مستند بانک `loanNumber` دارد.

### فیلدهای پاسخ

| فیلد | نوع و معنا |
|---|---|
| `schema_version` | `simulator-installment-schedule-1` |
| `deployment_scope` | `LOCAL_SIMULATOR_ONLY` |
| `loan_number` | رشته؛ تسهیلات مورد پرسش |
| `availability` | `AVAILABLE` یا `UNAVAILABLE` |
| `reason` | در حالت معتبر `null`؛ در غیر این صورت `SCHEDULE_NOT_DECLARED` یا `SCHEDULE_STATE_MISMATCH` |
| `schedule_revision` | رشتهٔ SHA-256 یا `null`؛ نسخهٔ کل برنامه و وضعیت ردیف‌های آن |
| `currency` | `IRR` |
| `allocation_policy` | `EXACT_TARGET` |
| `complete` | بولی؛ در این نسخه `true`؛ به‌تنهایی به معنی قابل استفاده بودن نیست و باید `availability` نیز کنترل شود. |
| `items` | آرایهٔ کامل اقساط معتبر؛ در حالت ناموجود/نامعتبر خالی |
| `request_nonce` | رشته؛ همان nonce درخواست |
| `observed_at`, `expires_at` | عدد صحیح Unix؛ اعتبار مشاهده ۱۲۰ ثانیه |

هر عضو `items`:

| فیلد | نوع و معنا |
|---|---|
| `installment_id` | رشته؛ شناسهٔ **محلی شبیه‌ساز**، ۱ تا ۱۲۸ کاراکتر از حروف انگلیسی، ارقام، `_` و `-` |
| `sequence` | عدد صحیح؛ ترتیب یک‌مبنا در برنامهٔ کامل |
| `due_date` | رشتهٔ جلالی `YYYY-MM-DD` با رقم‌های انگلیسی و صفرگذاری ثابت |
| `calendar` | `JALALI` |
| `original_amount_irr` | عدد صحیح مثبت؛ مبلغ اصلی ردیف |
| `outstanding_amount_irr` | عدد صحیح نامنفی؛ ماندهٔ پرداخت‌نشده |
| `paid_amount_irr` | عدد صحیح نامنفی؛ مبلغ پرداخت‌شده |
| `status` | `PAID` برای ماندهٔ صفر؛ `PARTIALLY_PAID` برای ماندهٔ مثبت و پرداخت قبلی؛ در غیر این صورت `UNPAID` |
| `target_revision` | SHA-256 وضعیت همین هدف؛ مقدار را عیناً در محافظ برگردانید. |

تاریخ‌ها از manifest معتبر همان دادهٔ آزمایشی می‌آیند؛ تاریخ از `payDate`، مبلغ تسهیلات یا تعداد اقساط حدس زده نمی‌شود. برنامهٔ خراب یا ناسازگار، مجوز انتخاب یک قسط ایجاد نمی‌کند. پاسخ صفحه‌بندی ندارد؛ حداکثر مجموعهٔ معتبر ۵۰۰ ردیف است.

### تشخیص پرداخت‌شده، سررسیدشده و سررسیدگذشته

- **پرداخت‌شده:** `outstanding_amount_irr == 0` یا `status == "PAID"`.
- **سررسیدشده با مانده:** مانده مثبت و تاریخ سررسید کوچک‌تر یا مساوی روز جاری تهران. جمع‌های اصلاح‌شدهٔ GetInstallments همین تعریف را دارند.
- **سررسیدگذشته با مانده:** مانده مثبت و تاریخ سررسید **پیش از** روز جاری تهران. قسط سررسید امروز در این دستهٔ محدودتر نیست.
- **آینده:** تاریخ سررسید پس از روز جاری تهران؛ ممکن است پیشاپیش پرداخت جزئی یا کامل شده باشد.

**محدودیت مهم `delayDay`:** در این بسته `loanRows[].delayDay` مقدار ذخیره‌شدهٔ fixture است و با گذشت زمان دوباره محاسبه نمی‌شود؛ داده‌های فعلی صفر دارند. صفر بودن آن اثبات نبود قسط معوق نیست. سند Installment.pdf در جدول `LoanRowBean` صفحهٔ ۱۰، برای `delayDay` فقط نوع nullable `int` را معرفی می‌کند و فرمول محاسبه ارائه نمی‌دهد. جریمه یا قاعدهٔ روزهای تأخیر از آن استنباط نشده است. انتخاب اقساط سررسیدگذشته را از **`due_date` معتبر، روز تهران و ماندهٔ مثبت** انجام دهید؛ `payStatus`/`status` به‌تنهایی تاریخ سررسید را تعیین نمی‌کنند.

برای L1001/L2001 برنامهٔ سررسید در دادهٔ فعلی اعلام نشده است؛ از API ردیف‌ها می‌توان وضعیت پرداخت را دید، اما نمی‌توان تاریخ سررسید یا معوق بودن را نتیجه گرفت. در GetInstallments جمع‌های سررسید این تسهیلات تا زمانی که مانده دارند `null` است؛ پس از تسویهٔ کامل، صفر است.

## ۵. POST installments/rows

ورودی، احراز هویت و اعتبار ۱۲۰ثانیه‌ای دقیقاً مانند استعلام schedule است. خروجی، ردیف‌های موجود را بدون ایجاد شناسه یا تاریخ ساختگی برمی‌گرداند. این مسیر برای پرداخت دقیق ردیفی که سررسید آن مشخص نیست نیز قابل استفاده است.

| فیلد پاسخ | نوع و معنا |
|---|---|
| `schema_version` | `simulator-installment-rows-1` |
| `deployment_scope` | `LOCAL_SIMULATOR_ONLY` |
| `representation` | `STORED_ROW_SNAPSHOT` |
| `allocation_policy` | `EXACT_SNAPSHOT_ROW` |
| `loan_number` | رشته؛ شماره تسهیلات |
| `loan_amount_irr` | عدد صحیح یا `null`؛ مبلغ کل تسهیلات |
| `currency` | `IRR` |
| `availability` | `AVAILABLE` یا `UNAVAILABLE` |
| `reason` | `null` یا `ROW_STATE_INVALID`, `ROW_COLLECTION_LIMIT`, `DECLARED_SCHEDULE_STATE_MISMATCH` |
| `complete` | در تصویر معتبر `true`؛ در حالت نامعتبر `false` |
| `snapshot_revision` | SHA-256 کل تصویر تسهیلات یا `null` |
| `items` | آرایهٔ کامل و بدون صفحه‌بندی؛ در حالت نامعتبر خالی |
| `request_nonce`, `observed_at`, `expires_at` | مطابق بخش مشترک؛ اعتبار ۱۲۰ ثانیه |

هر عضو `items`:

| فیلد | نوع و معنا |
|---|---|
| `row_position` | عدد صحیح ۱ تا ۵۰۰؛ جایگاه در **همین تصویر کامل** |
| `target_revision` | SHA-256 هدف و تصویر مربوط |
| `outstanding_amount_irr`, `paid_amount_irr` | عدد صحیح نامنفی ریال |
| `status` | همان سه مقدار `PAID`, `PARTIALLY_PAID`, `UNPAID` |
| `penalty_amount_irr` | عدد صحیح؛ در این مدل معتبر صفر |
| `delay_days` | عدد صحیح نامنفی؛ بازتاب `delayDay` ذخیره‌شده، بدون محاسبهٔ تازه |
| `payment_timestamp` | رشتهٔ زمان پرداخت ذخیره‌شده یا `null` |
| `due_date`, `calendar` | در این نمایش هر دو `null`؛ برای تاریخ معتبر به schedule رجوع کنید. |

`row_position` شناسهٔ قسط بانک نیست و شمارهٔ ردیف یک صفحهٔ فیلترشدهٔ GetInstallments هم نیست. آن را فقط همراه `snapshot_revision` و `target_revision` همین تصویر استفاده کنید. اگر schedule اعلام‌شده خراب باشد، rows راهی برای دور زدن آن نیست و `DECLARED_SCHEDULE_STATE_MISMATCH` می‌دهد. نبود واقعی schedule با خرابی schedule تفاوت دارد.

## ۶. پرداخت یک قسط مشخص و هدرهای پیگیری

API مستند پرداخت، `POST /Bank/v2/Installment/Pay` با شناسهٔ `pay_installment` است. در بدنهٔ آن **`installmentId`، `installment_id` یا `row_position` وجود ندارد**. بدنه دقیقاً همان شش فیلد بانک را دارد:

```json
{
  "additionalDescription":"پرداخت آزمایشی قسط انتخاب‌شده",
  "amount":100000,
  "loanNumber":"L1004",
  "depositNumber":"<owned-open-deposit>",
  "isOtherInstallment":false,
  "saveLoanNumber":false
}
```

بدون محافظ محلی، مبلغ از ابتدای ردیف‌های موجود به مانده‌های پرداخت‌نشده تخصیص می‌یابد و می‌تواند بیش از یک ردیف را پوشش دهد. برای تخصیص دقیق، بدنهٔ بانک را حفظ کنید و محافظ را در هدر بگذارید. محافظ اختیاری است، اما اگر استفاده شود سه هدر پیگیری زیر و مرحلهٔ دقیق `FINAL:0` هم الزامی‌اند:

| هدر | مقدار |
|---|---|
| `X-Sophia-Operation-Ref` | `operation_ref` ثابت عملیات؛ مثال UUID به‌شکل hex |
| `X-Sophia-Phase-Ref` | برای پرداخت محافظت‌شده دقیقاً `FINAL:0` |
| `X-Sophia-Payload-Digest` | `payload_digest` ثابت و ۶۴حرفی |
| `X-Sophia-Installment-Guard` | JSON canonical محافظ، UTF-8، سپس Base64URL **بدون `=` انتهایی** |

سقف هدر محافظ ۴۰۹۶ کاراکتر است. کلید اضافی داخل محافظ مجاز نیست. مقادیر عددی محافظ باید عدد صحیح باشند؛ `amount_irr` باید مثبت و حداکثر برابر `expected_outstanding_irr` باشد. مبلغ در بدنهٔ Pay نیز برای استفاده از محافظ باید integer باشد، نه مقدار JSON مانند `100000.0`.

هر دو محافظ فقط برای تسهیلات **خود مشتری** با `isOtherInstallment=false` و حساب باز متعلق به همان مشتری پذیرفته می‌شوند. نسخه‌ها با یکدیگر قابل ترکیب نیستند.

### محافظ نسخهٔ ۱: قسط دارای برنامهٔ سررسید

| کلید | مقدار |
|---|---|
| `schema_version` | `simulator-installment-guard-1` |
| `mode` | `EXACT_TARGET` |
| `loan_number` | همان شماره تسهیلات |
| `installment_id` | شناسهٔ عضو انتخاب‌شده از schedule |
| `schedule_revision` | نسخهٔ کل برنامهٔ دریافت‌شده |
| `target_revision` | نسخهٔ عضو انتخاب‌شده |
| `expected_outstanding_irr` | ماندهٔ دقیق عضو در زمان مشاهده |
| `amount_irr` | مبلغ پرداخت همین قسط |
| `currency` | `IRR` |

### محافظ نسخهٔ ۲: ردیف تصویر موجود

| کلید | مقدار |
|---|---|
| `schema_version` | `simulator-installment-guard-2` |
| `mode` | `EXACT_SNAPSHOT_ROW` |
| `loan_number` | همان شماره تسهیلات |
| `row_position` | جایگاه عضو انتخاب‌شده در پاسخ rows |
| `snapshot_revision` | نسخهٔ کل تصویر دریافت‌شده |
| `target_revision` | نسخهٔ عضو انتخاب‌شده |
| `expected_outstanding_irr` | ماندهٔ دقیق عضو در زمان مشاهده |
| `amount_irr` | مبلغ پرداخت همین ردیف |
| `currency` | `IRR` |

در اولین اجرای پرداخت، سرور نسخهٔ کل، نسخهٔ هدف، مانده، مالکیت و مبلغ را در همان تراکنش SQLite که برداشت در آن انجام می‌شود کنترل می‌کند. اگر وضعیت تغییر کرده باشد، 409 برمی‌گردد و درخواست جدید وجهی برداشت نمی‌کند. پس از پرداخت، نسخه‌ها تغییر می‌کنند و برای انتخاب تازه باید تصویر تازه گرفت. محافظ فیلد expiry ندارد؛ سرور تطبیق نسخه را اعمال می‌کند و کنترل تازگی ۱۲۰ثانیه‌ای پاسخ بر عهدهٔ کلاینت است.

### نمونهٔ کامل: انتخاب قسط سررسیدگذشته و پرداخت دقیق

کد زیر از ریشهٔ بسته اجرا می‌شود، به کاربر `demo1` وارد می‌شود و حداکثر **۱۰۰٬۰۰۰ ریال** از یک قسط سررسیدگذشتهٔ L1004 می‌پردازد. برای تشخیص تاریخ از تابع تقویم موجود در همین بسته استفاده شده است. این مثال واقعاً موجودی و ماندهٔ قسط آزمایشی را تغییر می‌دهد.

```python
import base64
from datetime import datetime, timedelta
import json
from pathlib import Path
import secrets
import time
import uuid
from zoneinfo import ZoneInfo

from bank_api.installment_schedule import canonical, digest, _jalali_new_year
from client.bank_client import BankClient

BASE_URL = "http://192.168.250.199:7060"

def query_local(bank, path, body):
    nonce = secrets.token_urlsafe(24)
    answer = bank.extension(path, {**body, "request_nonce": nonce})
    stamp = int(time.time())
    if answer.get("deployment_scope") != "LOCAL_SIMULATOR_ONLY":
        raise RuntimeError("Unexpected extension scope")
    if answer.get("request_nonce") != nonce:
        raise RuntimeError("Query/response nonce mismatch")
    if not answer["observed_at"] <= stamp < answer["expires_at"]:
        raise RuntimeError("Expired observation or unsynchronized clock")
    return answer

def due_as_civil_date(jalali):
    year, month, day = map(int, jalali.split("-"))
    offset = (month - 1) * 31 if month <= 6 else 186 + (month - 7) * 30
    return _jalali_new_year(year) + timedelta(days=offset + day - 1)

def tracked_exact_pay(bank, payment, guard):
    tracking = {
        "operation_ref": uuid.uuid4().hex,
        "phase_ref": "FINAL:0",
        "payload_digest": digest({"operation": "pay_installment",
                                  "payload": payment, "guard": guard}),
    }
    guard_header = base64.urlsafe_b64encode(
        canonical(guard).encode("utf-8")).decode("ascii").rstrip("=")
    headers = {
        "X-Sophia-Operation-Ref": tracking["operation_ref"],
        "X-Sophia-Phase-Ref": tracking["phase_ref"],
        "X-Sophia-Payload-Digest": tracking["payload_digest"],
        "X-Sophia-Installment-Guard": guard_header,
    }
    # Persist the exact intent BEFORE sending the debit request.
    journal = Path("client-state") / (tracking["operation_ref"] + ".json")
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps({"tracking": tracking, "payment": payment,
                                  "guard": guard, "headers": headers},
                                 ensure_ascii=False, indent=2), encoding="utf-8")
    print("Recovery file:", journal)
    receipt = bank.call("pay_installment", payment, headers=headers)
    proof = query_local(bank, "/__simulator/v1/operations/status", tracking)
    assert proof["outcome"] == "SUCCEEDED" and proof["effect_committed"] is True
    assert proof["provider_ref"] == str(receipt["data"]["transactionId"])
    assert proof["allocation_evidence"]["guard_digest"] == digest(guard)
    print(json.dumps({"receipt": receipt, "proof": proof}, ensure_ascii=False, indent=2))
    return receipt, proof

with BankClient(BASE_URL) as bank:
    bank.login_demo("demo1")
    document = query_local(bank, "/__simulator/v1/installments/schedule",
                           {"loan_number": "L1004"})
    assert document["schema_version"] == "simulator-installment-schedule-1"
    assert document["availability"] == "AVAILABLE" and document["complete"] is True
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    overdue = [row for row in document["items"]
               if row["outstanding_amount_irr"] > 0
               and due_as_civil_date(row["due_date"]) < today]
    if not overdue:
        raise RuntimeError("No unpaid past-due installment in this current state")
    selected = min(overdue, key=lambda row: (row["due_date"], row["sequence"]))
    amount = min(100_000, selected["outstanding_amount_irr"])
    accounts = bank.call("get_customer_deposits")["data"]["items"]
    source = next(a["depositNumber"] for a in accounts
                  if a["depositState"] == "OPEN" and a["availableBalance"] >= amount)
    payment = {"additionalDescription": "exact overdue installment",
               "amount": amount, "loanNumber": document["loan_number"],
               "depositNumber": source, "isOtherInstallment": False,
               "saveLoanNumber": False}
    guard = {"schema_version": "simulator-installment-guard-1", "mode": "EXACT_TARGET",
             "loan_number": document["loan_number"],
             "installment_id": selected["installment_id"],
             "schedule_revision": document["schedule_revision"],
             "target_revision": selected["target_revision"],
             "expected_outstanding_irr": selected["outstanding_amount_irr"],
             "amount_irr": amount, "currency": "IRR"}
    tracked_exact_pay(bank, payment, guard)
```

برای تعریف «سررسیدشده شامل امروز»، شرط `< today` در انتخاب مثال به `<= today` تبدیل می‌شود. `canonical` در کد جاری JSON را با `sort_keys=True`، `ensure_ascii=False`، `separators=(",", ":")` و `allow_nan=False` تولید می‌کند. `digest`، SHA-256 متن UTF-8 همین canonical است. ترکیب ورودی `payload_digest` در مثال یک قرارداد ثابت کلاینت است؛ سرور قالب و یکسان‌ماندن این digest را کنترل می‌کند و بدنهٔ واقعی/محافظ را جداگانه به رکورد پیگیری مقید می‌سازد. digest را از بدنهٔ رمز‌شده نسازید، چون رمزنگاری هر ارسال تصادفی است.

### نمونهٔ نسخهٔ ۲ برای ردیف بدون سررسید

پس از تعریف تابع‌های مثال قبلی، این قطعه L1001 را با نمایش rows می‌خواند و حداکثر **۱٬۰۰۰ ریال** به یک ردیف پرداخت‌نشده تخصیص می‌دهد. این انتخاب دربارهٔ معوق‌بودن ردیف ادعایی ندارد.

```python
with BankClient(BASE_URL) as bank:
    bank.login_demo("demo1")
    document = query_local(bank, "/__simulator/v1/installments/rows",
                           {"loan_number": "L1001"})
    assert document["schema_version"] == "simulator-installment-rows-1"
    assert document["availability"] == "AVAILABLE" and document["complete"] is True
    selected = next(row for row in document["items"] if row["outstanding_amount_irr"] > 0)
    amount = min(1_000, selected["outstanding_amount_irr"])
    accounts = bank.call("get_customer_deposits")["data"]["items"]
    source = next(a["depositNumber"] for a in accounts
                  if a["depositState"] == "OPEN" and a["availableBalance"] >= amount)
    payment = {"additionalDescription": "exact snapshot row",
               "amount": amount, "loanNumber": document["loan_number"],
               "depositNumber": source, "isOtherInstallment": False,
               "saveLoanNumber": False}
    guard = {"schema_version": "simulator-installment-guard-2", "mode": "EXACT_SNAPSHOT_ROW",
             "loan_number": document["loan_number"], "row_position": selected["row_position"],
             "snapshot_revision": document["snapshot_revision"],
             "target_revision": selected["target_revision"],
             "expected_outstanding_irr": selected["outstanding_amount_irr"],
             "amount_irr": amount, "currency": "IRR"}
    tracked_exact_pay(bank, payment, guard)
```

## ۷. تکرار درخواست و بازیابی پس از قطع ارتباط

**Pay و TransferToOwn ساده، idempotent نیستند:** ارسال دوبارهٔ درخواست یکسان بدون پیگیری می‌تواند برداشت جدید ایجاد کند. برای Pay، تکرار می‌تواند دوباره از ماندهٔ همان ردیف یا ردیف بعدی کم کند. شکست شبکه یا نرسیدن پاسخ، دلیل کافی برای ارسال مجدد نیست.

برای درخواست دارای هدرهای پیگیری، `operation_ref`، `phase_ref`، `payload_digest`، بدنه و در صورت وجود محافظ را **پیش از ارسال** نگه دارید. تولید شناسهٔ جدید هنگام retry، محافظت از تکرار عملیات قبلی را از بین می‌برد.

| نوع درخواست | رفتار تکرار همان مرحله |
|---|---|
| Pay یا TransferToOwn بدون پیگیری | ممکن است عملیات مالی جدید انجام شود. |
| درخواست پیگیری‌شده بدون محافظ قسط | معمولاً 409؛ نتیجهٔ همان مرحله از operations/status خوانده شود. |
| Pay با محافظ نسخهٔ ۱ یا ۲، همان ورودی و همان پیگیری | اگر موفقیت و شاهد تخصیص ثبت شده باشد، همان `transactionId` قبلی بازمی‌گردد و برداشت تکرار نمی‌شود؛ رد قطعی ذخیره‌شده نیز دوباره همان خطا را می‌دهد. |
| همان شناسهٔ مرحله با بدنه، digest یا محافظ متفاوت | 409؛ شناسهٔ مرحله برای درخواست دیگری قابل استفاده نیست. |

برای بازیابی، فایل دقیق عملیات را انتخاب کنید و با همان مشتری دوباره وارد شوید. با استفاده از `query_local` تعریف‌شده در مثال:

```python
intent_file = Path("client-state/<operation_ref>.json")  # فایل چاپ‌شده پیش از پرداخت
intent = json.loads(intent_file.read_text(encoding="utf-8"))
with BankClient(BASE_URL) as bank:
    bank.login_demo("demo1")
    status = query_local(bank, "/__simulator/v1/operations/status", intent["tracking"])
    print(json.dumps(status, ensure_ascii=False, indent=2))
```

در `SUCCEEDED` رسید موجود را استفاده کنید. در `REJECTED_FINAL` علت رد را اصلاح کنید و فقط برای تصمیم تازه، مشاهده و عملیات تازه بسازید. در `UNKNOWN` یا `PENDING` نتیجه را موفق یا اجرا‌نشده اعلام نکنید و خودکار درخواست مالی جدید نفرستید. استعلام تازه، nonce تازه می‌خواهد، اما سه شناسهٔ عملیات اولیه ثابت می‌مانند. شناسه‌های guard و revision را با مقادیر یک مشاهدهٔ تازه جایگزین نکنید و سپس آن را retry همان عملیات قبلی ننامید.

## ۸. خطاها و مرجع کد همین بسته

| وضعیت HTTP | موارد مرتبط |
|---|---|
| 400 | قالب ورودی/nonce/محافظ نامعتبر، کلید اضافه، Query برای POST، هدر محافظ روی استعلام، یا رمزنگاری نامعتبر |
| 401 | API Key، توکن یا نشست بانکی نامعتبر/منقضی، هویت ناسازگار یا تسهیلات نامجاز |
| 409 | ناسازگاری digest، مرحلهٔ تکراری، محافظ کهنه، یا تفاوت مبلغ/تسهیلات با محافظ |
| 413 | عبور از حد اندازهٔ بدنه |
| 415 | Content-Type نامناسب برای بدنهٔ JSON |
| 429 | عبور از محدودیت تعداد درخواست سرویس |
| 500 | خطای داخلی؛ برای درخواست مالی نتیجه باید با همان شناسهٔ قبلی بررسی شود. |

`UNAVAILABLE` در schedule/rows خطای HTTP نیست؛ پاسخ 200 با دلیل دقیق است. از آرایهٔ خالی آن نتیجه نگیرید که تسهیلات قسط یا بدهی ندارد.

مرجع پیاده‌سازی این فصل: `bank_api/app.py`، `bank_api/operation_tracking.py`، `bank_api/installment_schedule.py`، `bank_api/installment_rows.py`، `bank_api/simulator.py` و `client/bank_client.py` در همین بسته. این افزونه‌ها از فهرست OpenAPI بانک کنار گذاشته شده‌اند؛ این مرجع، قرارداد محلی آن‌هاست.

چهار قطعهٔ Python این فصل با کلاینت همین بسته، رمزنگاری واقعی درخواست/پاسخ و پایگاه دادهٔ موقت اجرا شده‌اند: استعلام قابلیت‌ها، پرداخت محافظت‌شدهٔ نسخهٔ ۱ به مبلغ ۱۰۰٬۰۰۰ ریال، پرداخت نسخهٔ ۲ به مبلغ ۱٬۰۰۰ ریال و بازیابی نتیجهٔ موفق. این بررسی از مسیر HTTP داخلی برنامه انجام شده و به نشانی سرور مقصد متصل نشده است.
