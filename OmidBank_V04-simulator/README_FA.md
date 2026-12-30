# راهنمای کامل Bank Simulator مستقل امیدبانک

**نسخهٔ تحویل:** `2.2.1-standalone.20261215`

> [راهنمای داده‌های دمو](docs/RICH_DEMO_FA.md) را قبل از راه‌اندازی بخوانید. پروفایل پیش‌فرض بستهٔ مستقل و Compose اکنون `rich-v2` است. این پروفایل با شناسایی کاربران آزمایشی، دادهٔ قبلی را یک بار غنی می‌کند. مبالغ پایهٔ این راهنما ماندهٔ جاری نیستند.

**نشانی مشترک شما و هم‌تیمی:** `http://192.168.250.199:7060`
**تاریخ مبنا:** ۱۵ آذر ۱۴۰۵ / 2026-12-06

این بسته، خودِ شبیه‌ساز بانک را با دو کاربر موجود در سورس اجرا می‌کند. APIها، دادهٔ اولیه، ذخیرهٔ وضعیت، رمزنگاری و ابزار آزمون لازم داخل همین پروژه قرار دارند. پس از راه‌اندازی، هر دو کلاینت به همین نشانی درخواست می‌فرستند. هر کاربر حساب‌ها و نشست خودش را دارد؛ انتقال بین دو کاربر در وضعیت مشترک بانک ثبت می‌شود.

## راه‌اندازی روی 192.168.250.199 و پورت 7060

ZIP را استخراج و وارد پوشهٔ `bank-simulator` شوید؛ همان پوشه‌ای که `compose.yaml` در آن است. Docker Engine یا Docker Desktop و افزونهٔ Docker Compose باید روی میزبان آماده باشند. دریافت image پایه و بسته‌های Python فقط هنگام build به دسترسی شبکه نیاز دارد.

```bash
docker compose up -d --build
docker compose ps
```

تنظیم پیش‌فرض انتشار پورت دقیقاً `192.168.250.199:7060:7060` است. این IP باید روی یکی از رابط‌های شبکهٔ میزبان وجود داشته باشد. کانتینر روی پورت داخلی 7060 گوش می‌دهد و سرویس از این نشانی قابل استفاده است:

```text
http://192.168.250.199:7060
```

برای بررسی آماده‌بودن:

```bash
curl http://192.168.250.199:7060/health/ready
docker compose logs --tail 100 bank-simulator
```

در PowerShell می‌توانید از `curl.exe` یا دستور زیر استفاده کنید:

```powershell
Invoke-RestMethod -Uri 'http://192.168.250.199:7060/health/ready'
```

پاسخ آماده‌بودن شامل `status="ready"` و `mode="simulator"` است. عبارت `upstreamVerified=false` در همین پاسخ به معنی آماده‌نبودن شبیه‌ساز نیست.

آزمون اتصال دو کاربر از داخل کانتینر:

```bash
docker compose exec bank-simulator python scripts/smoke.py --base-url http://127.0.0.1:7060
```

این دستور، ورود و خواندن حساب‌ها، کارت‌ها، گردش و اقساط هر دو کاربر را بررسی می‌کند؛ انتقال یا پرداخت ایجاد نمی‌کند. اگر عمداً می‌خواهید یک انتقال 100000 ریالی از demo1 به demo2 و یک پرداخت قسط 100000 ریالی از demo1 ثبت شود، همان دستور را با `--transactions` اجرا کنید. در پروفایل این بسته، انتقال داخلی این آزمون کارمزد 1700 ریالی دارد.

### اتصال هم‌تیمی و مرورگر

هم‌تیمی هم باید آدرس `http://192.168.250.199:7060` را استفاده کند. `localhost` روی سیستم هم‌تیمی به سیستم خودش اشاره می‌کند. لازم است مسیر شبکه به این IP و ورودی TCP پورت7060 در فایروال میزبان مجاز باشد. در صورت خطای `cannot assign requested address`، IP میزبان با تنظیم انتشار هم‌خوان نیست؛ ابتدا همان IP واقعی میزبان را بررسی کنید.

درخواست‌های Python، curl و Postman معمولاً `Origin` ندارند و به CORS نیاز ندارند. برای درخواست مستقیم مرورگر، origin صفحه باید در `BANK_ALLOWED_ORIGINS` باشد. مقدارهای پیش‌فرض:

```dotenv
BANK_ALLOWED_ORIGINS=http://192.168.250.199:7060,http://localhost:3000,http://localhost:5173
```

اگر صفحهٔ شما یا هم‌تیمی origin دیگری دارد، مقدار دقیق آن شامل scheme، host و port را با ویرگول اضافه کنید؛ مسیر و `/` انتهایی ننویسید. `*` پشتیبانی نمی‌شود. سپس:

```bash
docker compose up -d
```

Preflight با `OPTIONS` برای origin مجاز بدون ورود بانکی پاسخ می‌گیرد؛ درخواست واقعی همچنان به API key و در موارد مربوط Bearer نیاز دارد. عبور preflight به معنی ورود به بانک نیست. احراز هویت با header انجام می‌شود و cookie لازم نیست.

### تنظیمات بسته

| تنظیم | مقدار پیش‌فرض | کاربرد |
|---|---|---|
| `BANK_BIND_IP` | `192.168.250.199` | IP میزبان برای انتشار پورت |
| `BANK_PORT` | `7060` | پورت قابل استفادهٔ کلاینت |
| `BANK_PUBLIC_URL` | `http://192.168.250.199:7060` | نشانی مرجع در OpenAPI |
| `BANK_API_KEY` | `<BANK_API_KEY>` | کلید مشترک آزمایشی برای هر دو کلاینت |
| `BANK_ALLOWED_HOSTS` | `192.168.250.199,localhost,127.0.0.1,bank-simulator` | Hostهای مجاز درخواست |
| `BANK_PASSWORD_CHANGE_PROFILE` | `unconfirmed` | تغییر رمزِ دارای قرارداد مبهم، پیش‌فرض409 |
| `BANK_SIM_PAYMENT_PROFILE` | `unconfirmed` | تولید لینک پرداختِ دارای قرارداد مبهم، پیش‌فرض409 |
| `PIP_INDEX_URL` | `https://package-mirror.liara.ir/repository/pypi/simple` | منبع دریافت وابستگی‌ها هنگام build |

این مقدارها در `.env` کنار Compose هستند. اگر mirror در دسترس نبود، `PIP_INDEX_URL=https://pypi.org/simple` را تنظیم و build را تکرار کنید. وابستگی‌ها با نسخه و hash از فایل قفل سورس نگه داشته شده‌اند؛ دریافت وابستگی یا image پایه، بخشی از build است.

پروفایل انتقال این بسته `sepah-demo-v2`، قالب رمزنگاری `nonce-tag-ciphertext` و پوستهٔ پاسخ `encryptedData` است. این مقادیر برای هر دو کلاینت یکسان‌اند. شماره‌ها، مبالغ، کارمزدها و محدودیت‌های fixture دادهٔ آزمایشی‌اند. سرویس در این توزیع فقط در حالت simulator اجرا می‌شود.

## دو کاربر موجود و اطلاعات اتصال

| کاربر | نام | `userName` | `password` | `nationalCode` | `mobileNumber` |
|---|---|---|---|---|---|
| اول | آرمان فرهمند | `demo1` | `<local-demo1-password>` | `0000000001` | `09000000001` |
| دوم | سپیده نیک‌پی | `demo2` | `<local-demo2-password>` | `0000000002` | `09000000002` |

نام کاربری و رمز از fixture موجود در سورس ارسالی حفظ شده‌اند. این جدول مربوط به پایگاه‌دادهٔ تازهٔ همین بسته است. اگر با API نام کاربری یا رمز را تغییر دهید، پایگاه‌دادهٔ پایدار مقدار جدید را نگه می‌دارد؛ restart مقدار اولیه را برنمی‌گرداند. رمزهای تصادفی یا تغییرات یک نصب دیگر در فایل سورس وجود ندارند و به این بسته منتقل نشده‌اند.

**API key مشترک:**

```text
<BANK_API_KEY>
```

**OTP آزمایشی:** `123456`. ابتدا API ارسال OTP مربوط را فراخوانی کنید؛ دانستن مقدار ثابت، ایجاد grant، اعتبار زمانی یا وابستگی آن به نشست را حذف نمی‌کند. پیامک واقعی ارسال نمی‌شود.

کلید عمومی RSA برای کلاینت در `keys/simulator-public.pem` است. سرور از `keys/simulator-private.pem` استفاده می‌کند. این جفت‌کلید مخصوص دادهٔ آزمایشی همین بسته است و عمداً برای اجرای قابل تکرار همراه بسته قرار گرفته است؛ کلید بانک واقعی نیست. هم‌تیمی برای اتصال فقط به کلید عمومی، نشانی سرور، API key و اطلاعات کاربر نیاز دارد.


### کلید عمومی مشترک همین بسته

کلاینت می‌تواند همین PEM را ذخیره کند؛ فقط کلید عمومی برای رمزکردن درخواست لازم است:

```pem
-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAzOwxc0uG2szknXPVR8GO
B8lt6qrhYV95Lr/X6+d8pQUVMerOxL9qJY4DyrG+7C7n7LkfnqH7JWaUjbtKeoep
Tc919zj+/sDXN3Fv1qITpuNU1xg6cV2BUMhTW1m7Fg010zkNnmzrUOOTPmbYP9Wp
oKV5MCS5wmaS/7sdtQSpt3h9nXoOyPqCrVUdCx7PFxdeqE90wUHXLHWHzXNkXi+b
9w3YIkKk7ruoMUz0LU+vglwd+bZlocdm8hGfeD0uJrt2s2AKYeCkvKA4uO44Q5jU
RDNL853nGBWre+WNlVHQbkmk4vJlFhkbHQSm/deNt8AIP5IAE+Ntv9pr8J3tP5jK
XDA3tjV9idll0U3vASuUl+YVBJSJssV/9To517ELiYtod+yebtdXb8EfiiXq+7Bs
nAdhsk9/6UDTamoE4ECkcbXNjj4QyVHoJk7zej/nmqUgjBU+G8M4im/Qdupctw1O
Tefkis8qKYkxN3j0Kpt9V+Qygadm58xn5o+Ky2uULQoXAgMBAAE=
-----END PUBLIC KEY-----
```

## قرارداد مشترک HTTP و رمزنگاری

برای همهٔ APIهای بانک:

```http
X-Api-Key: <BANK_API_KEY>
Accept: application/json
```

برای همهٔ عملیات به‌جز دریافت اولیهٔ توکن:

```http
Authorization: Bearer <accessToken>
```

در بدنهٔ JSON، نام و بزرگی حروف فیلدها دقیقاً مطابق قرارداد است. شماره کارت، حساب، شبا، کد ملی و موبایل را به‌صورت string نگه دارید؛ صفر ابتدایی نباید حذف شود. `required`، امکان `null` و داشتن مقدار خالی سه مفهوم جدا هستند. جدول هر API مشخص می‌کند چه چیزی قابل ارسال است. نام‌های نامعمول مستند مانند `refranceNumber` یا `refrenceCode` به سلیقهٔ کلاینت اصلاح نشده‌اند.

در API رمز‌شده، JSONهای آموزشی این راهنما **متن قبل از رمزنگاری** هستند. روی شبکه باید این پوسته ارسال شود:

```json
{
  "encryptedKey": "<base64 RSA encrypted AES key text>",
  "encryptedData": "<base64 nonce + tag + ciphertext>"
}
```

مراحل دقیق کلاینت این بسته:

1. برای هر درخواست، کلید تصادفی AES با32 بایت و nonce تصادفی12 بایتی بسازید.
2. JSON را UTF-8 و با AES-256-GCM، بدون AAD، رمز کنید؛ tag برابر16 بایت است.
3. `encryptedData` برابر Base64 اتصال `nonce + tag + ciphertext` است.
4. **متن UTF-8 کلید AES که قبلاً Base64 شده** را با کلید عمومی RSA و padding `PKCS#1 v1.5` رمز کنید؛ Base64 خروجی در `encryptedKey` قرار می‌گیرد. RSA روی32 بایت خام AES اجرا نمی‌شود.
5. پاسخ موفق API رمز‌شده معمولاً فقط `encryptedData` دارد. آن را با همان کلید AES درخواست و با nonce/tag موجود در پاسخ رمزگشایی کنید.

اندازه‌ها و padding از مستند رمزنگاری آمده‌اند. ترتیب دقیق بایت‌ها و پوستهٔ پاسخ در اسناد بانک کامل تعیین نشده؛ ترتیب بالا **قرارداد صریح همین شبیه‌ساز** است. هر دو کلاینت باید همین قرارداد را مصرف کنند. برای رمزنگاری درخواست جدید از nonce قبلی استفاده نکنید.

پوستهٔ پس از رمزگشایی:

```json
{
  "data": {},
  "statusCode": 1,
  "message": null,
  "isSuccess": true
}
```

`data` در هر API مدل خودش را دارد؛ نمونهٔ بالا تنها پوسته را نشان می‌دهد. کد موفق بعضی عملیات1 و بعضی200 است. وضعیت HTTP، `isSuccess` و `statusCode` را جدا بررسی کنید. خطاهای زودهنگام احراز هویت، schema یا رمزگشایی ممکن است حتی برای مسیر رمز‌شده، JSON plaintext باشند. کلاینت نمونه این حالت را پشتیبانی می‌کند.

GETهای مستند بدنه ندارند؛ ورودی query فقط در API مشخص‌شده ارسال می‌شود. در برخی APIهای DELETE بدنهٔ plaintext وجود دارد؛ نوع متد به‌تنهایی تعیین‌کنندهٔ رمزنگاری نیست. جدول هر عملیات مرجع است.

### کلاینت Python همراه بسته

از ریشهٔ همین پروژه، `client.bank_client.BankClient` قابل import است. این کلاینت، متد/مسیر، شکل GET، رمزنگاری و رمزگشایی را از قرارداد مشترک مصرف می‌کند. در ماشین توسعه، وابستگی‌های Python لازم را نصب کنید:

```bash
python -m pip install --require-hashes -r requirements.lock
python -m client.bank_client --base-url http://192.168.250.199:7060 --user demo1 login
python -m client.bank_client --base-url http://192.168.250.199:7060 --user demo2 call get_customer_deposits
```

روش بدون نصب Python روی میزبان، از کانتینر اجراشده:

```bash
docker compose exec bank-simulator python -m client.bank_client --base-url http://127.0.0.1:7060 --user demo1 login
```

در CLI، `call` ابتدا وارد بانک می‌شود و سپس عملیات انتخاب‌شده را اجرا می‌کند؛ در استفادهٔ برنامه‌ای، یک نمونهٔ `BankClient` و نشست آن را برای چند عملیات نگه دارید. برای JSON طولانی یا جلوگیری از مشکل نقل‌قول PowerShell از `--json-file` استفاده کنید:

```bash
python -m client.bank_client --user demo1 call get_loan_list --json-file client/payloads/loan-list.json
```

اگر API key را تغییر دادید، به کلاینت هم `--api-key` بدهید یا متغیر محیطی `BANK_API_KEY` را تنظیم کنید. تغییر فایل `.env` به‌تنهایی محیط Python روی ماشین دیگر را تغییر نمی‌دهد.

## ترتیب راهنمای APIها

فصل‌های API به ترتیب ورود و نشست، اطلاعات حساب، انتقال وجه، تسهیلات و اقساط، و سپس خدمات باقی‌مانده هستند. در هر فصل، کاربرد، شکل درخواست، خروجی، محدودیت‌ها و منبع مستند آمده است. توضیحات «افزونه‌های محلی» در انتهای راهنما مربوط به امکانات خود شبیه‌ساز است و با قرارداد API بانک مخلوط نشده است.

مرجع ماشین‌خوان مشترک داخل بسته در `contracts/operations.json` و `contracts/openapi.json` است. SHA256 رجیستری این نسخه برابر `7e28158b99a8da03da18a29c7dc96f2cab3e65b276dac5b53f3e8a014bdf6a7d` است و در فیلد `x-contract-sha256` خروجی OpenAPI سرور هم برمی‌گردد؛ هر دو کلاینت می‌توانند با آن نسخهٔ قرارداد مشترک را کنترل کنند. نسخهٔ OpenAPI سرور نیز از `http://192.168.250.199:7060/openapi.json` قابل دریافت است. در OpenAPI، `x-plaintext-request-schema` مدل پیش از رمزنگاری و `x-decrypted-response-schema` مدل پس از رمزگشایی است. مسیر مشترک دو عملیات انتقال با `x-operation-ids` مشخص می‌شود.

صفحهٔ اختیاری `http://192.168.250.199:7060/docs` از همین OpenAPI استفاده می‌کند؛ فایل‌های نمایشی Swagger را از CDN می‌گیرد و برای بارگذاری آن‌ها ممکن است اینترنت لازم باشد. خود API، فایل Markdown، JSON قرارداد و کلاینت نمونه پس از build به آن CDN وابسته نیستند. Swagger رمزنگاری plaintext را خودکار انجام نمی‌دهد؛ برای APIهای رمز‌شده از کلاینت نمونه یا پوستهٔ رمز‌شدهٔ درست استفاده کنید.


## مرجع کامل API شبیه‌ساز مستقل بانک امید

نسخه راهنما: ۲۰۲۶-۱۲-۰۶ — نشانی پایه: `http://192.168.250.199:7060`

این فایل قرارداد و رفتار **همین شبیه‌ساز مستقل** را برای توسعه و آزمون تیم توضیح می‌دهد. ۱۳۶ عملیات مستند، ۳۰۴ ردیف فیلد ورودی و ۱۲۰۳ ردیف فیلد خروجی اختصاصی، با تمام مدل‌های تو در تو و شاخه‌ها، در ادامه آمده‌اند. عدد ردیف فیلد شامل ظرف object/array و شاخه‌های جایگزین است؛ تعداد فیلدهای برگ یکتا نیست. ۱۳۶ عملیات روی ۱۳۵ جفت method/path اصلی قرار می‌گیرند و با ۷ alias مستند، مجموع مسیرهای یکتا **۱۴۲** است. چهار ارجاع ناقص خلافی بدون مدل تفصیلی جزو این ۱۳۶ عملیات اجرایی نیستند.

قراردادها از اسناد اصلی استخراج و با جدول‌های ورودی/خروجی بررسی شده‌اند. هرجا متن بانک مدل، enum، رابطه شناسه‌ها یا رفتار را تعیین نکرده، تصمیم محلی شبیه‌ساز با همین عنوان مشخص شده است. این بسته برای داده و فرایند آزمایشی است؛ قرارداد ناقص بانک از روی پاسخ موفق شبیه‌ساز کامل فرض نمی‌شود. توضیحات کامل ابهام‌ها، پروفایل‌های آزمایشی و ارجاع‌های بدون قرارداد در [فصل ابهام‌های قرارداد](#contract-notes) آمده است. راه‌اندازی و استفاده از کلاینت نمونه در بخش راه‌اندازی همین راهنما است.

## روش خواندن و فراخوانی

### نشانی، هدر و هویت

تمام URLهای این فایل با `http://192.168.250.199:7060` نوشته شده‌اند. هر درخواست بانکی باید `X-Api-Key` داشته باشد. به جز `get_token`، هدر `Authorization: Bearer <accessToken>` نیز الزامی است. کلید مشترک پیش‌فرض بسته `<BANK_API_KEY>` است؛ مقدار اجرایی تابع تنظیمات راه‌اندازی است. OTP آزمایشی پیش‌فرض `123456` است؛ پیامک واقعی ارسال نمی‌شود.

`GetToken` شماره موبایل و کد ملی مشتری فعال را بررسی و توکن یک‌ساعته می‌سازد. `LoginUM` با همان مالک توکن و نام کاربری/رمز، مجوز بانکی یک‌ساعته (پیش‌فرض قابل تنظیم) برقرار می‌کند. توکن جدید LoginUM به‌صورت پیش‌فرض یک ساعت اعتبار دارد؛ مجوز بانکی توکن‌های همان گروه نشست نیز تا همان زمان فعال می‌شود. این دو لایه یکی نیستند: داشتن Bearer معتبر همیشه به معنی داشتن نشست بانکی معتبر نیست. `refreshToken` بازگشتی مصنوعی است؛ API مستقل تمدید نشست در اسناد و این فهرست ارائه نشده است. زمان‌های مذکور سیاست اجرایی این شبیه‌سازند. [منبع هویت: Get Deposit And Card List.pdf صفحات ۳–۴ و LoginUM.pdf صفحات ۵–۷؛ اجرای محلی: bank_api/simulator.py، invoke و _issue_login_grant.]

در جدول هر API، «نشست بانکی لازم» دقیقاً الزام محلی همان عملیات را نشان می‌دهد. اسناد گروه‌های موبایل، وضعیت کارت، امتیاز، هدیه، چک و WebView تنها API key و Bearer را تصریح کرده‌اند و LoginUM را پیش‌نیاز نکرده‌اند؛ مدل محلی نیز bank_session=false دارد. اسناد سرمایه‌گذاری و عوارض صریحاً ورود بانکی می‌خواهند. همه کنترل‌های مالکیت مستقل از این تفاوت برقرارند.

### ورودی ساده، query و رمز‌شده

هدر `Content-Type: application/json` برای بدنه JSON استفاده می‌شود. نام کلیدها و بزرگی/کوچکی حروف URL دقیق است؛ فقط aliasهای صریح هر عملیات پذیرفته می‌شوند. GET بدنه ندارد؛ فقط `get_sejam_token` با `nationalCode` و `get_car_plate_detail` با `id` query مستند دارند. query ناشناخته یا کلید query تکراری رد می‌شود. سایر ورودی‌ها در بدنه JSON قرار می‌گیرند. برای POST رمز‌شده با مدل خالی، plaintext برابر `{}` است و همان رمز می‌شود.

در API دارای رمزنگاری، JSON کاربردی جدول ورودی داخل پوسته زیر منتقل می‌شود:

```json
{"encryptedKey":"<Base64 RSA ciphertext>","encryptedData":"<Base64 GCM envelope>"}
```

کلید AES تصادفی ۳۲ بایت، nonce دوازده بایت و tag شانزده بایت است. RSA از PKCS#1 v1.5 استفاده می‌کند و ورودی RSA، **متن UTF-8ِ Base64 کلید AES** است. `encryptedKey` نتیجه RSA را Base64 می‌کند. در پروفایل این بسته، `encryptedData=Base64(nonce || tag || ciphertext)` و پاسخ رمز‌شده به شکل `{"encryptedData":"..."}` با همان کلید AES و nonce تازه برمی‌گردد. داده JSON پس از رمزگشایی همان پوسته پاسخ پایین است. کلیدهای PEM در `keys/` و کلاینت نمونه در بسته قرار دارند. [Encryption-omidbank.pdf صفحات ۳–۵؛ bank_api/crypto.py.]

ترتیب بسته GCM و نام پوسته پاسخ در سند بانک ارائه نشده است؛ `nonce-tag-ciphertext` و `encryptedData` قرارداد صریح محلی‌اند. برای اتصال مستقیم به بانک، این دو باید مستقل تأیید شوند. خطاهای اولیه هدر/مجوز، JSON، query، پوسته رمز و رمزگشایی به صورت JSON ساده برمی‌گردند. حتی اگر رمزگشایی موفق شده باشد، رد schema درخواست یا خطای مرحله انتخاب قرارداد می‌تواند ساده باشد؛ بنابراین انتخاب روش خواندن پاسخ فقط از روی encrypted بودن مسیر صحیح نیست. خطای BankError حین اجرای عملیات پس از انتخاب قرارداد، با همان AES رمز می‌شود. کلاینت باید هم پوسته خطای ساده و هم پاسخ encryptedData را تشخیص دهد.

### پوسته پاسخ و تفسیر موفقیت

موفقیت HTTP معمولاً `200` است. **statusCode داخل JSON مستقل از HTTP است** و بسته به API مقدار موفق `1` یا `200` دارد؛ مقدار دقیق در هر بخش آمده است. فیلدهای statusCode/status درون `data` نیز از statusCode پوسته مستقل‌اند.

| فیلد | نوع | حضور | null | معنی |
| --- | --- | --- | --- | --- |
| `data` | مدل اختصاصی یا null | الزامی | بله در پوسته | نتیجه همان عملیات؛ فیلدهای تو در تو در بخش API |
| `statusCode` | integer | الزامی | خیر | کد نتیجه کاربردی، مستقل از HTTP |
| `message` | string یا null | الزامی | بله | پیام نتیجه |
| `isSuccess` | boolean | الزامی | خیر | موفقیت کاربردی درخواست |

مثال شکل موفق ساده: `{"data":{},"statusCode":200,"message":"با موفقیت انجام شد","isSuccess":true}`. محتوای data باید با API انتخاب‌شده تطبیق داشته باشد؛ این مثال جایگزین مدل اختصاصی نیست. هر پاسخ موفق پیش از برگرداندن با schema اعتبارسنجی می‌شود؛ تراکنش مالی در صورت خطای داخلی قرارداد ثبت نمی‌شود. [bank_api/errors.py، bank_api/app.py و bank_api/simulator.py.]

### خطاهای مشترک محلی

| HTTP | statusCode کاربردی | معنای عملی |
| --- | --- | --- |
| 400 | معمولاً 400 | JSON، schema، نوع فیلد، بدنه/query، رمزنگاری، مبلغ، OTP یا وضعیت گردش کار نامعتبر؛ متن message شرط رد را توضیح می‌دهد |
| 401 | 220 | نبود/اشتباه بودن API key یا Bearer، هویت نامنطبق، حساب غیرفعال یا دسترسی غیرمجاز؛ نشست بانکی هنوز برقرار نشده نیز به این خانواده می‌رسد |
| 401 | 403 | مجوز خدمات بانکی قبلاً برقرار شده و اکنون منقضی است؛ LoginUM دوباره لازم است |
| 403 | 220 یا 403 | Origin مجاز نیست یا محدودیت سیاست/کنترل محلی فعال است؛ با statusCode=403ِ انقضای نشست که HTTP401 دارد یکسان نیست |
| 409 | 409 | رفتار یا مدل قرارداد نامشخص/پروفایل تأییدنشده، مانند تغییر رمز و تولید لینک در حالت unconfirmed؛ همچنین برخی مدل‌های opaque پشتیبانی‌نشده |
| 413 | 413 | حجم بدنه یا query بیش از حد تنظیم‌شده |
| 415 | 415 | Content-Type نامعتبر برای بدنه |
| 429 | 429 | محدودیت نرخ محلی |
| 500 | 500 | خطای داخلی؛ ناسازگاری schema قبل از commit موجب rollback می‌شود، اما خطای عمومی 500 به‌تنهایی نتیجه مالی را ثابت نمی‌کند و وضعیت/رسید باید بررسی شود |

جدول بالا **نگاشت کدهای محلی این شبیه‌ساز** است، نه فهرست جامع خطاهای بانک. URL یا method ثبت‌نشده می‌تواند 404/405 چارچوب HTTP بدهد و الزاماً پوسته بانکی ندارد. رد Host یا preflight نیز ممکن است پاسخ 400 ساده چارچوب باشد. خطاهای حوزه‌ای در بخش هر API با پیش‌شرط آن توضیح داده شده‌اند. [bank_api/errors.py و bank_api/app.py.]

### معنی ستون‌های schema

«الزام حضور» و «null مجاز» دو موضوع جدا هستند. حذف فیلد optional با فرستادن null یکسان نیست. الزامی بودن فرزند یعنی اگر object والد در شاخه انتخاب‌شده وجود داشته باشد، آن فرزند باید حاضر باشد. در ردیف ظرف آرایه یا ریشه، «وابسته به ساختار والد» معنای عضو مستقل optional نمی‌دهد. `$.data` کلید اجباری پوسته است و در خطا یا پاسخ خالی می‌تواند null باشد؛ نوع اختصاصی آن برای حالت دارای داده در جدول آمده است.

`oneOf[n]` شاخه‌های بدیل را مشخص می‌کند و فقط یک شاخه می‌تواند منطبق باشد؛ `anyOf[n]` به معنی پذیرفته‌شدن دست‌کم یک شاخه است. `request_schema_alternatives[n]` مدل جایگزین صریح درخواست است. شاخه‌های مختلف را در یک بدنه مخلوط نکنید. `additionalProperties=false` یعنی فیلد اضافه رد می‌شود. ستون قیود فقط محدودیت ساختاری schema است؛ کنترل‌های مالکیت، مبلغ، ترتیب مراحل و enumهای عملیاتی اضافی در متن رفتار/پیش‌شرط آورده شده‌اند.

برچسب «شرح فنی افزوده‌شده» یعنی سند برای آن نام توضیح کافی نداده و توضیح کاربردی برای خواننده افزوده شده است؛ برچسب «تفسیر محلی/اصلاح توضیح» نیز متن کپی‌شده یا مبهم را مشخص می‌کند. نوشتارهایی مانند `depostInfo`، `refrenceCode`، `refranceNumber` و `recieverName` عین قرارداد حفظ شده‌اند. املای مرتب‌تر را بدون alias مستند به API نفرستید.

## فهرست بخش‌ها و عملیات


### [۱. احراز هویت، ورود، نشست و حساب کاربری](#group-auth) — 11 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 001 | [دریافت توکن دسترسی](#op-get_token) | `get_token` |
| 002 | [ورود به خدمات بانکی](#op-login_um) | `login_um` |
| 003 | [ارسال رمز تأیید تغییر نام کاربری](#op-send_username_change_otp) | `send_username_change_otp` |
| 004 | [بررسی رمز تأیید تغییر نام کاربری](#op-verify_username_change_otp) | `verify_username_change_otp` |
| 005 | [تغییر نام کاربری](#op-change_username) | `change_username` |
| 006 | [ارسال رمز تأیید تغییر رمز عبور](#op-send_password_change_otp) | `send_password_change_otp` |
| 007 | [بررسی رمز تأیید تغییر رمز عبور](#op-verify_password_change_otp) | `verify_password_change_otp` |
| 008 | [تغییر رمز عبور](#op-change_password) | `change_password` |
| 009 | [دریافت مقررات غیرفعال‌سازی](#op-get_deactivation_agreements) | `get_deactivation_agreements` |
| 010 | [ارسال رمز غیرفعال‌سازی حساب کاربری](#op-send_deactivation_otp) | `send_deactivation_otp` |
| 011 | [تأیید غیرفعال‌سازی حساب کاربری](#op-verify_deactivation_otp) | `verify_deactivation_otp` |

### [۲. اطلاعات مشتری، حساب‌ها، کارت‌ها، شبا، مانده و صورتحساب](#group-accounts) — 5 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 012 | [دریافت اطلاعات مشتری](#op-get_customer_info) | `get_customer_info` |
| 013 | [دریافت فهرست سپرده‌های مشتری](#op-get_customer_deposits) | `get_customer_deposits` |
| 014 | [دریافت فهرست کارت‌های مشتری](#op-get_my_cards) | `get_my_cards` |
| 015 | [تبدیل شماره کارت به شبا](#op-convert_card_number_to_iban) | `convert_card_number_to_iban` |
| 016 | [صورتحساب دسته‌بندی‌شده سپرده](#op-get_categorized_transaction_report) | `get_categorized_transaction_report` |

### [۳. انتقال وجه: کارت، حساب، ساتنا، پایا، پل و موبایل](#group-transfers) — 25 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 017 | [استعلام اطلاعات کارت مقصد](#op-inquiry_destination_card) | `inquiry_destination_card` |
| 018 | [دریافت کلید پرداخت](#op-get_withdraw_payment_token) | `get_withdraw_payment_token` |
| 019 | [ارسال رمز پویای کارت](#op-send_harim_otp) | `send_harim_otp` |
| 020 | [انتقال کارت به کارت](#op-card_transfer) | `card_transfer` |
| 021 | [دریافت جزئیات تراکنش](#op-get_transaction_detail) | `get_transaction_detail` |
| 022 | [فهرست سپرده و کارت مجاز برای انتقال؛ مدل pan/serviceType](#op-get_transfer_deposit_and_card_list) | `get_transfer_deposit_and_card_list` |
| 023 | [اعتبارسنجی انتقال هوشمند](#op-validate_smart_transfer) | `validate_smart_transfer` |
| 024 | [دریافت سقف‌های انتقال](#op-get_transfer_limits) | `get_transfer_limits` |
| 025 | [انتقال بین حساب‌های خود](#op-transfer_to_own) | `transfer_to_own` |
| 026 | [انتقال داخلی به دیگران؛ مرحله استعلام](#op-transfer_to_other_step1) | `transfer_to_other_step1` |
| 027 | [انتقال داخلی به دیگران؛ مرحله تأیید](#op-transfer_to_other_step2) | `transfer_to_other_step2` |
| 028 | [انتقال داخلی به دیگران؛ اعمال با رمز](#op-transfer_to_other_step3) | `transfer_to_other_step3` |
| 029 | [ثبت انتقال ساتنا](#op-satna) | `satna` |
| 030 | [تأیید انتقال ساتنا](#op-approve_satna) | `approve_satna` |
| 031 | [ثبت انتقال پایا](#op-paya) | `paya` |
| 032 | [تأیید انتقال پایا](#op-approve_paya) | `approve_paya` |
| 033 | [ثبت انتقال پل](#op-pol) | `pol` |
| 034 | [تأیید انتقال پل](#op-approve_pol) | `approve_pol` |
| 035 | [ارسال رمز پویای کارت در انتقال هوشمند](#op-send_smart_harim_otp) | `send_smart_harim_otp` |
| 036 | [کارت به کارت هوشمند](#op-smart_card_transfer) | `smart_card_transfer` |
| 037 | [جزئیات انتقال با شناسه؛ مسیر مستند TransactionLimit](#op-get_transfer_transaction) | `get_transfer_transaction` |
| 038 | [دریافت وضعیت انتقال با شماره موبایل](#op-get_mobile_transfer) | `get_mobile_transfer` |
| 039 | [فعال یا غیرفعال کردن انتقال با موبایل](#op-change_mobile_transfer_active_state) | `change_mobile_transfer_active_state` |
| 040 | [تغییر سپرده‌ی انتقال با موبایل](#op-change_mobile_transfer_deposit_number) | `change_mobile_transfer_deposit_number` |
| 041 | [قوانین و مقررات انتقال با موبایل](#op-get_mobile_transfer_agreements) | `get_mobile_transfer_agreements` |

### [۴. تسهیلات، اقساط پرداخت‌شده، مانده و سررسید و پرداخت قسط](#group-loans) — 10 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 042 | [دریافت فهرست تسهیلات](#op-get_loan_list) | `get_loan_list` |
| 043 | [دریافت جزئیات تسهیلات](#op-get_loan_detail) | `get_loan_detail` |
| 044 | [دریافت فهرست اقساط](#op-get_installments) | `get_installments` |
| 045 | [استعلام صاحب تسهیلات](#op-get_loan_owner_info) | `get_loan_owner_info` |
| 046 | [پرداخت قسط](#op-pay_installment) | `pay_installment` |
| 047 | [فعال‌سازی پرداخت خودکار اقساط](#op-set_loan_auto_payment) | `set_loan_auto_payment` |
| 048 | [ثبت تسهیلات دیگران](#op-add_installment_payment_other) | `add_installment_payment_other` |
| 049 | [فهرست تسهیلات ذخیره‌شده دیگران](#op-get_installments_others) | `get_installments_others` |
| 050 | [ویرایش تسهیلات ذخیره‌شده دیگران](#op-update_installments_other) | `update_installments_other` |
| 051 | [حذف تسهیلات ذخیره‌شده دیگران](#op-delete_installments_other) | `delete_installments_other` |

### [۵. تغییر وضعیت کارت](#group-card_status) — 2 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 052 | [ارسال رمز یکبار مصرف تغییر وضعیت کارت](#op-send_card_status_otp) | `send_card_status_otp` |
| 053 | [تایید رمز و تغییر وضعیت کارت](#op-verify_card_status_otp) | `verify_card_status_otp` |

### [۶. امتیاز و انتقال امتیاز تسهیلات](#group-facility_score) — 6 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 054 | [دریافت امتیاز تسهیلات](#op-get_facility_score_summary) | `get_facility_score_summary` |
| 055 | [دریافت جزئیات امتیاز تسهیلات](#op-get_facility_score) | `get_facility_score` |
| 056 | [فهرست انواع نسبت (انتقال امتیاز)](#op-get_facility_relation_types) | `get_facility_relation_types` |
| 057 | [استعلام انتقال امتیاز تسهیلات](#op-inquiry_facility_score) | `inquiry_facility_score` |
| 058 | [ارسال رمز یکبار مصرف انتقال امتیاز](#op-send_facility_score_otp) | `send_facility_score_otp` |
| 059 | [تایید رمز یکبار مصرف انتقال امتیاز](#op-verify_facility_score_otp) | `verify_facility_score_otp` |

### [۷. کارت هدیه، پیش‌فاکتور، صدور و پرداخت](#group-gift) — 18 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 060 | [دریافت قوانین و مقررات](#op-get_gift_card_agreements) | `get_gift_card_agreements` |
| 061 | [دریافت معرفی سرویس](#op-get_gift_card_introduction) | `get_gift_card_introduction` |
| 062 | [بررسی دسترس‌پذیری طرح کارت هدیه](#op-get_gift_card_design_availability) | `get_gift_card_design_availability` |
| 063 | [موضوعات کارت هدیه](#op-get_gift_card_tags) | `get_gift_card_tags` |
| 064 | [طرح‌های کارت هدیه](#op-get_gift_card_designs) | `get_gift_card_designs` |
| 065 | [متن‌های کارت هدیه](#op-get_gift_card_texts) | `get_gift_card_texts` |
| 066 | [بسته‌بندی‌های کارت هدیه](#op-get_gift_card_packages) | `get_gift_card_packages` |
| 067 | [جزئیات بسته‌بندی کارت هدیه](#op-get_gift_card_package_detail) | `get_gift_card_package_detail` |
| 068 | [مبالغ شارژ کارت هدیه](#op-get_gift_card_charges) | `get_gift_card_charges` |
| 069 | [استعلام صلاحیت مالی پیش از صدور کارت هدیه](#op-inquiry_gift_card_financial) | `inquiry_gift_card_financial` |
| 070 | [استعلام نشانی کد پستی](#op-inquiry_gift_card_postal_code) | `inquiry_gift_card_postal_code` |
| 071 | [دریافت اطلاعات کاربر](#op-get_gift_card_user_information) | `get_gift_card_user_information` |
| 072 | [به روزرسانی پیش فاکتور سفارش](#op-update_gift_card_order_preview) | `update_gift_card_order_preview` |
| 073 | [دریافت پیش فاکتور سفارش](#op-get_gift_card_order_preview) | `get_gift_card_order_preview` |
| 074 | [صدور اولیه کارت هدیه و ایجاد رمز پرداخت](#op-issue_gift_card) | `issue_gift_card` |
| 075 | [تأیید رمز و پرداخت کارت هدیه](#op-verify_gift_card_payment_otp) | `verify_gift_card_payment_otp` |
| 076 | [فهرست کارت‌های هدیه](#op-get_gift_cards) | `get_gift_cards` |
| 077 | [جزئیات کارت هدیه](#op-get_gift_card_detail) | `get_gift_card_detail` |

### [۸. چک صیادی، صدور، پذیرش، انتقال و عودت](#group-cheques) — 19 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 078 | [فهرست منوهای چک](#op-get_cheque_menu) | `get_cheque_menu` |
| 079 | [لیست دسته چک ها](#op-inquiry_cheque_book_list) | `inquiry_cheque_book_list` |
| 080 | [لیست برگ چک ها](#op-inquiry_cheque) | `inquiry_cheque` |
| 081 | [استعلام چک با شناسه صیادی برای ثبت کننده](#op-inquiry_sayad_cheque_by_issuer) | `inquiry_sayad_cheque_by_issuer` |
| 082 | [استعلام چک با شناسه صیادی برای ثبت کننده به همراه چک کردن مالک](#op-inquiry_sayad_cheque_by_issuer_with_holder) | `inquiry_sayad_cheque_by_issuer_with_holder` |
| 083 | [استعلام چک با شناسه صیادی برای مالک](#op-inquiry_sayad_cheque_by_holder) | `inquiry_sayad_cheque_by_holder` |
| 084 | [استعلام چک با شناسه صیادی برای انتقال](#op-inquiry_sayad_cheque_by_transfer) | `inquiry_sayad_cheque_by_transfer` |
| 085 | [استعلام چک با شناسه صیادی برای عودت](#op-inquiry_sayad_cheque_by_giveback) | `inquiry_sayad_cheque_by_giveback` |
| 086 | [استعلام شخص حقیقی یا حقوقی](#op-inquiry_sayad_receiver_name) | `inquiry_sayad_receiver_name` |
| 087 | [ثبت اولیه اطلاعات چک](#op-init_issue_sayad_cheque) | `init_issue_sayad_cheque` |
| 088 | [ویرایش اطلاعات اولیه چک](#op-update_issue_sayad_cheque) | `update_issue_sayad_cheque` |
| 089 | [دریافت اطلاعات اولیه چک](#op-get_issue_sayad_cheque) | `get_issue_sayad_cheque` |
| 090 | [ثبت چک](#op-issue_sayad_cheque) | `issue_sayad_cheque` |
| 091 | [دریافت گیرنده منتخب](#op-get_selected_cheque_recipients) | `get_selected_cheque_recipients` |
| 092 | [حذف گیرنده منتخب](#op-remove_selected_cheque_recipient) | `remove_selected_cheque_recipient` |
| 093 | [ثبت یادآور چک](#op-set_cheque_reminder) | `set_cheque_reminder` |
| 094 | [تایید یا عدم تایید چک](#op-accept_or_reject_sayad_cheque) | `accept_or_reject_sayad_cheque` |
| 095 | [انتقال چک](#op-transfer_sayad_cheque) | `transfer_sayad_cheque` |
| 096 | [عودت چک](#op-give_back_sayad_cheque) | `give_back_sayad_cheque` |

### [۹. سجام و سرمایه‌گذاری](#group-investment) — 10 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 097 | [درخواست کد تأیید سجام](#op-get_sejam_token) | `get_sejam_token` |
| 098 | [تأیید کد سجام برای صندوق‌های انتخابی](#op-check_sejam_token) | `check_sejam_token` |
| 099 | [فهرست صندوق‌های سرمایه‌گذاری فعال](#op-get_active_investment_funds) | `get_active_investment_funds` |
| 100 | [دارایی سرمایه‌گذار در صندوق‌ها](#op-get_investment_profile) | `get_investment_profile` |
| 101 | [فهرست درخواست‌های صدور و ابطال](#op-get_investment_appeals) | `get_investment_appeals` |
| 102 | [گردش حساب سرمایه‌گذار در صندوق](#op-get_investment_turnover) | `get_investment_turnover` |
| 103 | [اطلاعات هویتی و بانکی سرمایه‌گذار](#op-get_investor_info) | `get_investor_info` |
| 104 | [اعتبارسنجی درخواست صدور یا ابطال](#op-validate_investment_request) | `validate_investment_request` |
| 105 | [ثبت درخواست ابطال واحدهای صندوق](#op-register_investment_redemption) | `register_investment_redemption` |
| 106 | [جزئیات صندوق با کد ثبت](#op-get_investment_fund_details) | `get_investment_fund_details` |

### [۱۰. پلاک خودرو، خلافی ذخیره‌شده و عوارض جاده‌ای](#group-vehicles) — 6 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 107 | [ثبت پلاک خودرو](#op-add_car_plate) | `add_car_plate` |
| 108 | [ویرایش پلاک خودرو](#op-update_car_plate) | `update_car_plate` |
| 109 | [فهرست پلاک‌های ثبت‌شدهٔ کاربر](#op-get_car_plates) | `get_car_plates` |
| 110 | [حذف پلاک ثبت‌شدهٔ کاربر](#op-delete_car_plate) | `delete_car_plate` |
| 111 | [جزئیات پلاک و آخرین جرایم](#op-get_car_plate_detail) | `get_car_plate_detail` |
| 112 | [استعلام عوارض جاده‌ای](#op-inquiry_freeway_tolls) | `inquiry_freeway_tolls` |

### [۱۱. تولید لینک پرداخت](#group-payment) — 1 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 113 | [تولید لینک درگاه پرداخت برای خدمت مشخص](#op-generate_payment_url) | `generate_payment_url` |

### [۱۲. نشانی وب‌ویوی خدمات](#group-webviews) — 23 عملیات

| شماره | عملیات | شناسه |
| --- | --- | --- |
| 114 | [دریافت آدرس وب‌ویو کیف پول داریک](#op-get_webview_wallet_darik_url) | `get_webview_wallet_darik_url` |
| 115 | [دریافت آدرس وب‌ویو امید داریک](#op-get_webview_omid_darik_url) | `get_webview_omid_darik_url` |
| 116 | [دریافت آدرس وب‌ویو امید سلامت](#op-get_webview_omid_health_url) | `get_webview_omid_health_url` |
| 117 | [دریافت آدرس وب‌ویو مشاوره‌ی مهارت (سماسو)](#op-get_webview_samasoo_skill_advice_url) | `get_webview_samasoo_skill_advice_url` |
| 118 | [دریافت آدرس وب‌ویو مشاوره‌ی شغلی (سماسو)](#op-get_webview_samasoo_job_advice_url) | `get_webview_samasoo_job_advice_url` |
| 119 | [دریافت آدرس وب‌ویو تسهیلات اشتغال‌زایی (سماسو)](#op-get_webview_samasoo_job_creation_facilities_url) | `get_webview_samasoo_job_creation_facilities_url` |
| 120 | [دریافت آدرس وب‌ویو جذب و استخدام (سماسو)](#op-get_webview_samasoo_recruitment_and_employment_url) | `get_webview_samasoo_recruitment_and_employment_url` |
| 121 | [دریافت آدرس وب‌ویو رزومه‌ساز (سماسو)](#op-get_webview_samasoo_resume_maker_url) | `get_webview_samasoo_resume_maker_url` |
| 122 | [دریافت آدرس وب‌ویو آموزش (سماسو)](#op-get_webview_samasoo_education_url) | `get_webview_samasoo_education_url` |
| 123 | [دریافت آدرس وب‌ویو الماس](#op-get_webview_almas_url) | `get_webview_almas_url` |
| 124 | [دریافت آدرس وب‌ویو افتتاح حساب](#op-get_webview_opening_account_url) | `get_webview_opening_account_url` |
| 125 | [دریافت آدرس وب‌ویو پذیرندگان (مرچنت)](#op-get_webview_merchant_url) | `get_webview_merchant_url` |
| 126 | [دریافت آدرس وب‌ویو نانینو (نانوا)](#op-get_webview_baker_nanino_url) | `get_webview_baker_nanino_url` |
| 127 | [دریافت آدرس وب‌ویو هتل](#op-get_webview_hotel_url) | `get_webview_hotel_url` |
| 128 | [دریافت آدرس وب‌ویو نئوتور](#op-get_webview_neo_tour_url) | `get_webview_neo_tour_url` |
| 129 | [دریافت آدرس وب‌ویو نئوپرواز](#op-get_webview_neo_parvaz_url) | `get_webview_neo_parvaz_url` |
| 130 | [دریافت آدرس وب‌ویو بیمه](#op-get_webview_bimeh_url) | `get_webview_bimeh_url` |
| 131 | [دریافت آدرس وب‌ویو بیمه‌ی اربعین](#op-get_webview_arbain_bimeh_url) | `get_webview_arbain_bimeh_url` |
| 132 | [دریافت آدرس وب‌ویو نانینو (خریدار)](#op-get_webview_buyer_nanino_url) | `get_webview_buyer_nanino_url` |
| 133 | [دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری زر](#op-get_webview_zar_investment_fund_url) | `get_webview_zar_investment_fund_url` |
| 134 | [دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری گنجینه](#op-get_webview_ganjineh_investment_fund_url) | `get_webview_ganjineh_investment_fund_url` |
| 135 | [دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری بازر](#op-get_webview_bazr_investment_fund_url) | `get_webview_bazr_investment_fund_url` |
| 136 | [دریافت آدرس وب‌ویو امید کراد](#op-get_webview_omid_krad_url) | `get_webview_omid_krad_url` |

<a id="group-auth"></a>

## ۱. احراز هویت، ورود، نشست و حساب کاربری

### شروع عملی: توکن، ورود و نشست

ترتیب معمول شروع یک کلاینت این است:

1. `GetToken` با کد ملی و موبایل همان کاربر؛ دریافت `data.accessToken`.
2. `LoginUM` با Bearer مرحله قبل و بدنهٔ رمز‌شدهٔ `userName/password`.
3. نگهداری `data.accessToken` جدید LoginUM و ارسال آن در درخواست‌های بعدی.

اولین درخواست، plaintext است و Bearer نمی‌خواهد:

```bash
curl -X POST 'http://192.168.250.199:7060/thirdparty/v2/Identity/GetToken' \
  -H 'X-Api-Key: <BANK_API_KEY>' \
  -H 'Content-Type: application/json' \
  --data '{"mobileNumber":"09000000001","nationalCode":"0000000001"}'
```

نمونهٔ کامل برنامه‌ای؛ متد `call` رمزنگاری موردنیاز هر عملیات را اعمال می‌کند:

```python
from client.bank_client import BankClient

with BankClient("http://192.168.250.199:7060") as bank:
    token_response = bank.call("get_token", {
        "mobileNumber": "09000000001",
        "nationalCode": "0000000001"
    })
    login_response = bank.call("login_um", {
        "userName": "demo1",
        "password": "<local-demo1-password>"
    })
    # bank.token اکنون accessToken پاسخ LoginUM است.
    print(bank.call("get_customer_deposits")["data"])
```

روش کوتاه همان جریان:

```python
with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo2")
    print(bank.call("get_customer_deposits")["data"])
```

GetToken در این شبیه‌ساز توکن یک‌ساعته می‌دهد؛ LoginUM مجوز بانکی و توکن جدید یک‌ساعته (پیش‌فرض قابل تنظیم) ایجاد می‌کند. API بانکیِ نیازمند نشست با صرف GetToken قابل استفاده نیست. پس از انقضا، جریان GetToken و LoginUM را دوباره اجرا کنید. `refreshToken` در پاسخ وجود دارد، اما endpoint تمدید مستقل در اسناد این بسته تعریف نشده است. غیرفعال‌سازی حساب، خروج موقت یا تمدید نشست نیست؛ آن را برای logout استفاده نکنید.

هر کلاینت توکن خودش را نگه دارد. دو کلاینت می‌توانند با دو کاربر متفاوت، یا حتی با نشست‌های مستقل یک کاربر، وارد شوند؛ grant تأیید OTP و شناسه‌های مرحله‌ای میان نشست‌های مستقل قابل تعویض نیستند. تغییر موجودی یا پرداخت مربوط به خود کاربر است و در تمام نشست‌های او دیده می‌شود.

جریان تغییر نام کاربری به‌ترتیب `send_username_change_otp`، `verify_username_change_otp` و `change_username` است. توکن تأیید را از پاسخ مرحلهٔ verify بردارید. تغییر رمز نیز همین الگوی سه‌مرحله‌ای را دارد، اما مرحلهٔ نهایی در تنظیم پیش‌فرض به علت تعارض مدل مستند409 می‌دهد. مسیر verify با `Password-change` و `password-change` هر دو ثبت‌اند؛ نام فیلدهای درخواست تغییر نکرده است.



دریافت توکن با `GetToken` آغاز می‌شود. در عملیات دارای «نشست بانکی: لازم»، سپس `LoginUM` را با همان هویت انجام دهید. تغییر نام کاربری و رمز عبور هرکدام سه مرحله ارسال OTP، تأیید OTP و اعمال تغییر دارند؛ OTP این دو جریان با هم قابل جایگزینی نیست. غیرفعال‌سازی حساب کاربری با تأیید OTP اعمال می‌شود. برای فعال‌سازی دوباره، API مستندی در مجموعه اسناد وجود ندارد.

<a id="op-get_token"></a>

### API 001 — دریافت توکن دسترسی

شناسه قرارداد: `get_token`

با شماره موبایل و کد ملی، توکن دسترسی مشتری را برای فراخوانی سرویس‌ها دریافت می‌کند. توکن و زمان انقضای آن در پاسخ بازمی‌گردد؛ X-Api-Key پیش‌نیاز است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/thirdparty/v2/Identity/GetToken` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/thirdpartybank/v2/Identity/GetToken` | LoginUM.pdf:3 |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** شماره موبایل و کد ملی باید دقیقاً متعلق به یک مشتری فعال در fixtures/customers.json باشند. این مرحله نام کاربری یا رمز بانکی نمی‌گیرد.

**رفتار و اثر بر وضعیت:** هویت و شماره همراه مشتری را با داده آزمایشی تطبیق می‌دهد و توکن یک‌ساعته متعلق به همان مشتری می‌سازد؛ هنوز نشست خدمات بانکی ایجاد نمی‌شود.

**خطاهای محتمل محلی:** API key اشتباه، کد ملی/موبایل نامنطبق یا حساب غیرفعال → HTTP 401 با statusCode=220. ساختار JSON نامعتبر → HTTP 400. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["mobileNumber", "nationalCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.mobileNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره‌ی موبایل؛ الزامی | Get Deposit And Card List.pdf؛ صفحه 3؛ جدول 2؛ نام جدول: mobileNumber |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی؛ الزامی | Get Deposit And Card List.pdf؛ صفحه 3؛ جدول 2؛ نام جدول: nationalCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول GetTokenResponse) | Cheque-Service-Reference.docx؛ جدول 3؛ نام جدول: data |
| `$.data.accessToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن دسترسی | Get Deposit And Card List.pdf؛ صفحه 4؛ جدول 1؛ نام جدول: accessToken |
| `$.data.expiredAt` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | زمان انقضای توکن | Get Deposit And Card List.pdf؛ صفحه 4؛ جدول 1؛ نام جدول: expiredAt |

#### نکته قرارداد و حدود این شبیه‌سازی

- مسیر دریافت توکن در اسناد با دو پیشوند thirdparty و thirdpartybank آمده است. هر دو مسیر در قرارداد محلی ثبت شده‌اند.
- اسناد جدید توکن، accessToken و expiredAt از نوع long را در خروجی ذکر می‌کنند؛ مقدار زمان انقضا را همراه توکن حفظ کنید.

#### منابع اصلی و محل قرارداد

- [S10](#source-s10) `Get Deposit And Card List.pdf`، صفحات فیزیکی 3، 4
- [S15](#source-s15) `MobileTransfer.docx`، بخش `GetToken / authentication preamble`
- [S02](#source-s02) `ChangeCardStatus.docx`، بخش `GetToken / authentication preamble`
- [S09](#source-s09) `FacilityScore.docx`، بخش `GetToken / authentication preamble`
- [S11](#source-s11) `GiftCard.docx`، بخش `GetToken / authentication preamble`
- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `GetToken / authentication preamble`
- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `GetToken / authentication preamble`
- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 3، 4
- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 3، 4
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_token`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `invoke`.

---

<a id="op-login_um"></a>

### API 002 — ورود به خدمات بانکی

شناسه قرارداد: `login_um`

ورود به خدمات بانکی و دریافت توکن‌های نشست را انجام می‌دهد. شکل ورودیِ نام کاربری/رمز و شکل شماره موبایل در خود سند متعارض‌اند و باید پیش از اتصال واقعی تعیین تکلیف شوند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/LoginUM` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer باید از GetToken همان مشتری باشد. در حالت پیش‌فرض userName و password را با هم بفرستید؛ شاخه فقط mobileNumber تنها با فعال‌سازی صریح BANK_SIM_ALLOW_MOBILE_LOGIN مجاز است.

**رفتار و اثر بر وضعیت:** با نام کاربری و رمز عبور مشتری ورود بانکی یک‌ساعته (پیش‌فرض قابل تنظیم) برقرار می‌کند و accessToken/refreshToken مصنوعی برمی‌گرداند؛ حالت فقط موبایل پیش‌فرض غیرفعال است.

**خطاهای محتمل محلی:** هویت Bearer با مشتری ورود مطابق نباشد یا رمز نادرست باشد → HTTP 401/statusCode=220. شاخه موبایلی غیرفعال یا داده نامعتبر نیز رد می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `oneOf` شامل 2 شاخه؛ دقیقاً یک شاخه باید منطبق شود.
- ریشه / oneOf[1]: `{"type": "object", "required": ["userName", "password"], "additionalProperties": false}`
- ریشه / oneOf[2]: `{"type": "object", "required": ["mobileNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.userName` | `oneOf[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری ورود به خدمات بانکی. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | LoginUM.pdf؛ صفحات 5, 6, 7 |
| `$.password` | `oneOf[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز عبور ورود به خدمات بانکی. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | LoginUM.pdf؛ صفحات 5, 6, 7 |
| `$.mobileNumber` | `oneOf[2]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | LoginUM.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: mobileNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | LoginUM.pdf؛ صفحات 5, 6, 7 |
| `$.data.accessToken` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توکن دسترسی که برای درخواست‌های بعدی در Authorization: Bearer ارسال می‌شود. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | LoginUM.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: accessToken |
| `$.data.biometricToken` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توکن مربوط به سازوکار بیومتریک؛ مقدار می‌تواند طبق schema خالی باشد. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | LoginUM.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: biometricToken |
| `$.data.refreshToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن بازآوری در پاسخ ورود؛ API بازآوری در اسناد این بسته تعریف نشده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | LoginUM.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: refreshToken |
| `$.data.statusCode` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | کد وضعیت درون مدل JSON؛ با HTTP status اشتباه نشود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | LoginUM.pdf؛ صفحات 5, 6, 7 |
| `$.data.isBankCustomer` | اصلی | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آیا کاربر مشتری بانک است؛ در شبیه‌ساز از وضعیت هویت مشتری ساخته می‌شود. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | LoginUM.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: isBankCustomer |
| `$.data.bankCustomerNumber` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره/شناسه مشتری بانکی؛ شبیه‌ساز شناسه مشتری مصنوعی را برمی‌گرداند. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | LoginUM.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: bankCustomerNumber |
| `$.data.hasTwoFactorAuthentication` | اصلی | `boolean \| integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | وضعیت احراز هویت دومرحله‌ای؛ قالب عدد/boolean در جدول و مثال سند متعارض است. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | LoginUM.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: hasTwoFactorAuthentication |

#### نکته قرارداد و حدود این شبیه‌سازی

- در جدول ورودی LoginUM شماره موبایل نوشته شده، اما نمونه درخواست شامل userName و password است. قرارداد محلی هر دو شکل مجزا را نگه می‌دارد؛ شکل معتبر بانک باید تأیید شود.
- نوع hasTwoFactorAuthentication در جدول عدد nullable و در نمونه boolean است؛ قرارداد محلی هر دو را می‌پذیرد.
- حالت فقط mobileNumber پیش‌فرض غیرفعال؛ تعارض جدول و مثال بانک حل نشده است.

#### منابع اصلی و محل قرارداد

- [S14](#source-s14) `LoginUM.pdf`، صفحات فیزیکی 5، 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `login_um`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-send_username_change_otp"></a>

### API 003 — ارسال رمز تأیید تغییر نام کاربری

شناسه قرارداد: `send_username_change_otp`

شروع فرایند تغییر نام کاربری با ارسال کد یکبارمصرف به مشتری؛ تغییر نام هنوز در این مرحله اعمال نمی‌شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/username-change/otp` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. plaintext برابر {} است. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** نشست بانکی معتبر لازم است. ورودی plaintext این شبیه‌ساز {} است؛ بدنه روی شبکه باید پوسته رمز‌شده باشد.

**رفتار و اثر بر وضعیت:** رمز یکبارمصرف با هدف تغییر نام کاربری در گروه نشست ذخیره می‌کند؛ پیامک واقعی ارسال نمی‌شود.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 5, 6 |

#### نکته قرارداد و حدود این شبیه‌سازی

- سند فقط پوسته رمزنگاری را برای درخواست ارسال OTP تعریف می‌کند و مدل plaintext روشن نیست. رمزکردن {} سیاست شبیه‌ساز است.

#### منابع اصلی و محل قرارداد

- [S05](#source-s05) `ChangeUserName.pdf`، صفحات فیزیکی 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_username_change_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-verify_username_change_otp"></a>

### API 004 — بررسی رمز تأیید تغییر نام کاربری

شناسه قرارداد: `verify_username_change_otp`

کد یکبارمصرف تغییر نام کاربری را اعتبارسنجی می‌کند و token لازم برای مرحله اعمال تغییر را تحویل می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/username-change/otp/verify` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** قبلاً OTP تغییر نام کاربری را در همین گروه نشست درخواست کرده باشید؛ otpCode با OTP هدف تغییر رمز یا غیرفعال‌سازی قابل جایگزینی نیست.

**رفتار و اثر بر وضعیت:** رمز یکبارمصرف تغییر نام کاربری را مصرف می‌کند و توکن تأیید یکبارمصرف با اعتبار ۱۲۰ ثانیه می‌سازد.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["otpCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.otpCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یک‌بارمصرف مرحله جاری. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 6, 7 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 6, 7 |
| `$.data.token` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تأیید مرحله قبل؛ نوع آن به جریان API وابسته است. نام در جدول سند: Token؛ نام مصرفی این schema: token. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحه 7؛ جدول 2؛ نام جدول: Token |

#### منابع اصلی و محل قرارداد

- [S05](#source-s05) `ChangeUserName.pdf`، صفحات فیزیکی 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `verify_username_change_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-change_username"></a>

### API 005 — تغییر نام کاربری

شناسه قرارداد: `change_username`

نام کاربری فعلی و جدید را با token حاصل از تأیید OTP دریافت و تغییر نام را اعمال می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/username` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** token معتبر و مصرف‌نشده خروجی تأیید OTP لازم است؛ currentUsername باید نام فعلی مشتری و newUsername در داده محلی یکتا باشد.

**رفتار و اثر بر وضعیت:** توکن تأیید، نام فعلی و یکتایی نام جدید را بررسی و نام کاربری مشتری را در وضعیت پایدار تغییر می‌دهد.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["currentUsername", "newUsername", "token"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.currentUsername` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری فعلی؛ در سند تغییر رمز نیز همین نام کپی شده و مبهم است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |
| `$.newUsername` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری جدید؛ در سند تغییر رمز نیز همین نام کپی شده و مبهم است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |
| `$.token` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تأیید مرحله قبل؛ نوع آن به جریان API وابسته است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `oneOf(object \| object)` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | oneOf[1].additionalProperties=false؛ oneOf[2].additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |
| `$.data.message` | `oneOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | متن پیام نتیجه. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |
| `$.data.success` | `oneOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | پرچم موفقیت در مدل داده همین سرویس. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |
| `$.data.token` | `oneOf[2]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تأیید مرحله قبل؛ نوع آن به جریان API وابسته است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserName.pdf؛ صفحات 8, 9 |

#### نکته قرارداد و حدود این شبیه‌سازی

- جدول پاسخ تغییر نام کاربری/رمز، message و success را تعریف می‌کند ولی نمونه JSON فیلد token دارد. قرارداد محلی هر دو شکل را حفظ کرده است.

#### منابع اصلی و محل قرارداد

- [S05](#source-s05) `ChangeUserName.pdf`، صفحات فیزیکی 8، 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `change_username`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-send_password_change_otp"></a>

### API 006 — ارسال رمز تأیید تغییر رمز عبور

شناسه قرارداد: `send_password_change_otp`

شروع فرایند تغییر رمز عبور با ارسال کد یکبارمصرف؛ مدل درونی درخواست در سند مشخص نشده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/password-change/otp` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. plaintext برابر {} است. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** نشست بانکی معتبر لازم است. ورودی plaintext این شبیه‌ساز {} است؛ این مرحله ابهام مدل مرحله نهایی تغییر رمز را رفع نمی‌کند.

**رفتار و اثر بر وضعیت:** رمز یکبارمصرف با هدف تغییر رمز عبور ایجاد می‌کند؛ انتقال پیامک شبیه‌سازی می‌شود.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 5, 6 |

#### نکته قرارداد و حدود این شبیه‌سازی

- سند فقط پوسته رمزنگاری را برای درخواست ارسال OTP تعریف می‌کند و مدل plaintext روشن نیست. رمزکردن {} سیاست شبیه‌ساز است.

#### منابع اصلی و محل قرارداد

- [S03](#source-s03) `ChangePassword.pdf`، صفحات فیزیکی 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_password_change_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-verify_password_change_otp"></a>

### API 007 — بررسی رمز تأیید تغییر رمز عبور

شناسه قرارداد: `verify_password_change_otp`

کد یکبارمصرف مربوط به تغییر رمز را تأیید و token مرحله نهایی را برمی‌گرداند؛ بزرگی حرف P در مسیر سرصفحه با مثال متفاوت است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/password-change/otp/verify` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/Password-change/otp/verify` | ChangePassword.pdf:6 (heading; the same page example uses lowercase password-change) |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** قبلاً OTP تغییر رمز را در همین گروه نشست درخواست کرده باشید. token خروجی را برای مرحله تغییر رمز حفظ کنید.

**رفتار و اثر بر وضعیت:** رمز یکبارمصرف تغییر رمز را مصرف و توکن تأیید کوتاه‌عمر صادر می‌کند.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["otpCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.otpCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یک‌بارمصرف مرحله جاری. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 6, 7 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 6, 7 |
| `$.data.token` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تأیید مرحله قبل؛ نوع آن به جریان API وابسته است. نام در جدول سند: Token؛ نام مصرفی این schema: token. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحه 7؛ جدول 2؛ نام جدول: Token |

#### نکته قرارداد و حدود این شبیه‌سازی

- سرصفحه ChangePassword.pdf صفحه ۶ شکل Password-change با P بزرگ و مثال همان صفحه شکل password-change با p کوچک دارد. این بسته هر دو URL را با alias صریح اجرا می‌کند؛ معنای بدنه و OTP در آن‌ها یکسان است.

#### منابع اصلی و محل قرارداد

- [S03](#source-s03) `ChangePassword.pdf`، صفحات فیزیکی 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `verify_password_change_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-change_password"></a>

### API 008 — تغییر رمز عبور

شناسه قرارداد: `change_password`

مرحله نهایی تغییر رمز عبور است، اما مدل ورودی سند از تغییر نام کاربری کپی شده و قابل اتکای قطعی نیست. قرارداد واقعی باید از بانک اصلاح‌شده دریافت شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/password` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** پیش‌فرض unconfirmed است. فقط برای آزمون محلی با BANK_PASSWORD_CHANGE_PROFILE=demo-documented-fields-as-passwords، currentUsername را رمز فعلی و newUsername را رمز جدید می‌گیرد؛ token نیز باید از تأیید OTP تغییر رمز باشد.

**رفتار و اثر بر وضعیت:** به علت ابهام نام فیلدهای مستند در تنظیم پیش‌فرض با 409 متوقف می‌شود؛ پروفایل صریح آزمایشی currentUsername/newUsername را به رمز قدیم/جدید تفسیر می‌کند.

**خطاهای محتمل محلی:** پروفایل unconfirmed → HTTP 409/statusCode=409 حتی اگر نام فیلدها از نظر schema معتبر باشد. در پروفایل آزمایشی، توکن/رمز قدیم نامعتبر یا منقضی رد می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["currentUsername", "newUsername", "token"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.currentUsername` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری فعلی؛ در سند تغییر رمز نیز همین نام کپی شده و مبهم است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |
| `$.newUsername` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری جدید؛ در سند تغییر رمز نیز همین نام کپی شده و مبهم است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |
| `$.token` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تأیید مرحله قبل؛ نوع آن به جریان API وابسته است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `oneOf(object \| object)` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | oneOf[1].additionalProperties=false؛ oneOf[2].additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |
| `$.data.message` | `oneOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | متن پیام نتیجه. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |
| `$.data.success` | `oneOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | پرچم موفقیت در مدل داده همین سرویس. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |
| `$.data.token` | `oneOf[2]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تأیید مرحله قبل؛ نوع آن به جریان API وابسته است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangePassword.pdf؛ صفحات 8, 9 |

#### نکته قرارداد و حدود این شبیه‌سازی

- جدول پاسخ تغییر نام کاربری/رمز، message و success را تعریف می‌کند ولی نمونه JSON فیلد token دارد. قرارداد محلی هر دو شکل را حفظ کرده است.
- سند تغییر رمز در صفحه ۸ فیلدهای currentUsername/newUsername/token و متن تغییر نام کاربری را تکرار کرده است. فیلد واقعی رمز قدیم/جدید تأیید نشده؛ شبیه‌ساز این عملیات را در تنظیم پیش‌فرض مسدود می‌کند.
- پروفایل پیش‌فرض unconfirmed؛ تغییر رمز مثبت فقط با BANK_PASSWORD_CHANGE_PROFILE=demo-documented-fields-as-passwords.

#### منابع اصلی و محل قرارداد

- [S03](#source-s03) `ChangePassword.pdf`، صفحات فیزیکی 8، 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `change_password`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_deactivation_agreements"></a>

### API 009 — دریافت مقررات غیرفعال‌سازی

شناسه قرارداد: `get_deactivation_agreements`

متن یا محتوای مقررات غیرفعال‌سازی حساب کاربری را برای نمایش به مشتری دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Identity/v3/Identity/deactive/user/agreements` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** نشست بانکی معتبر لازم است؛ خروجی فقط متن نمونه مقررات است.

**رفتار و اثر بر وضعیت:** متن صریحاً مصنوعی مقررات غیرفعال‌سازی برمی‌گرداند؛ متن مقررات بانک در داده‌های شبیه‌ساز نیست.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `string \| object \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserActiveState.pdf؛ صفحات 8 |

#### نکته قرارداد و حدود این شبیه‌سازی

- جدول مقررات غیرفعال‌سازی data را object nullable می‌نامد ولی نمونه رشته است؛ هر دو شکل در قرارداد محلی مجازند.

#### منابع اصلی و محل قرارداد

- [S04](#source-s04) `ChangeUserActiveState.pdf`، صفحات فیزیکی 8
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_deactivation_agreements`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-send_deactivation_otp"></a>

### API 010 — ارسال رمز غیرفعال‌سازی حساب کاربری

شناسه قرارداد: `send_deactivation_otp`

کد یکبارمصرف آغاز غیرفعال‌سازی حساب کاربری را ارسال می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v3/Identity/user/state/deactive` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** mobileNumber باید متعلق به مالک توکن باشد؛ حساب باید فعال و نشست معتبر باشد.

**رفتار و اثر بر وضعیت:** شماره همراه مشتری را بررسی و رمز یکبارمصرف غیرفعال‌سازی ایجاد می‌کند.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["mobileNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.mobileNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره همراه مربوط به مشتری یا مقصد این سرویس. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserActiveState.pdf؛ صفحات 5, 6 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserActiveState.pdf؛ صفحات 5, 6 |

#### منابع اصلی و محل قرارداد

- [S04](#source-s04) `ChangeUserActiveState.pdf`، صفحات فیزیکی 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_deactivation_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-verify_deactivation_otp"></a>

### API 011 — تأیید غیرفعال‌سازی حساب کاربری

شناسه قرارداد: `verify_deactivation_otp`

کد غیرفعال‌سازی را تأیید می‌کند تا حساب کاربری مطابق جریان مستند غیرفعال شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Identity/v3/Identity/deactive/otp/verify` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** OTP غیرفعال‌سازی همان گروه نشست لازم است. پس از موفقیت، دریافت توکن و استفاده از خدمات با این حساب غیرفعال رد می‌شود.

**رفتار و اثر بر وضعیت:** با تأیید رمز یکبارمصرف حساب کاربری را غیرفعال و مجوز خدمات بانکی نشست‌های آن مشتری را باطل می‌کند.

**خطاهای محتمل محلی:** تطبیق‌نداشتن هویت یا رمز، حساب غیرفعال، OTP نامعتبر/منقضی/مصرف‌شده، token تأیید نامعتبر، یا نام کاربری تکراری؛ مورد مرتبط با این مرحله اعمال می‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["otpCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.otpCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یک‌بارمصرف مرحله جاری. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserActiveState.pdf؛ صفحات 6, 7 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | ChangeUserActiveState.pdf؛ صفحات 6, 7 |

#### منابع اصلی و محل قرارداد

- [S04](#source-s04) `ChangeUserActiveState.pdf`، صفحات فیزیکی 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `verify_deactivation_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="group-accounts"></a>

## ۲. اطلاعات مشتری، حساب‌ها، کارت‌ها، شبا، مانده و صورتحساب

### شروع عملی: اطلاعات حساب، کارت، شبا و گردش

پس از ورود، `get_customer_deposits` شماره حساب، عنوان و نوع حساب، شبا، `balance` و `availableBalance` را می‌دهد. `get_my_cards` شماره کارت و ارتباط آن با شماره حساب را می‌دهد. برای اتصال این دو پاسخ، از `depositNumber` استفاده کنید. وجود کارت به معنی وجود حساب مستقل دیگری نیست.

```python
from client.bank_client import BankClient

with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    info = bank.call("get_customer_info", {"nationalCode": bank.national_code})["data"]
    accounts = bank.call("get_customer_deposits")["data"]["items"]
    cards = bank.call("get_my_cards", {"nationalCode": bank.national_code})["data"]["items"]
    conversion = bank.call("convert_card_number_to_iban", {
        "cardNumber": cards[0]["cardNumber"]
    })["data"]
    print(info, accounts, cards, conversion)

    statement = bank.call("get_categorized_transaction_report", {
        "depositNumber": accounts[0]["depositNumber"],
        "payId": "", "description": "", "pageSize": 50, "pageNumber": 0,
        "fromDate": 0, "toDate": 0,
        "actionType": None, "preDefinedDateSearch": None
    })["data"]
    print(statement)
```

در گردش، `bed` بدهکار و `bes` بستانکار است و طبق قرارداد به‌صورت string عددی برمی‌گردد؛ قبل از جمع به عدد تبدیل کنید. `balanceAmount` ماندهٔ پس از آن گردش است. کارمزد برداشت‌شده در `bed` مبدأ لحاظ می‌شود. در انتقال100000 ریالی با کارمزد1700، ردیف مبدأ `bed="101700"` و ردیف مقصد `bes="100000"` دارد.

برای این API، `pageNumber` از0 شروع می‌شود. `hasMoreItem=true` یعنی صفحهٔ بعد را بخوانید؛ خواندن تنها صفحهٔ اول، کل گردش نیست. `fromDate/toDate` در رفتار این شبیه‌ساز ثانیهٔ Unix هستند و0 یعنی نداشتن مرز. `actionType=null` همه،0 بستانکار و1 بدهکار است. شکل object این فیلتر و `preDefinedDateSearch` غیرnull به علت نبود مدل روشن مستند پشتیبانی معنایی نمی‌شوند. برای یک بازهٔ مشخص، timestamp عددی بفرستید.

موجودی اولیهٔ حساب‌ها و مشخصات کارت‌ها در جدول بعد مربوط به دیتابیس تازه است. انتقال و پرداخت آن‌ها را تغییر می‌دهد؛ راه‌اندازی مجدد، مانده را reset نمی‌کند. داده‌های سابقهٔ نمونه از ابتدا در گردش وجود دارند و فقط عملیات تازهٔ شما را شامل نمی‌شوند.

### حساب‌های اولیهٔ دو کاربر

مبالغ این جدول مانده پایه قبل از ثبت گردش غنی‌اند؛ در هر دو نسخهٔ غنی مانده پس از اعمال تراکنش‌های تاریخی از API خوانده می‌شود.

| کاربر | حساب | نوع | شماره حساب | شبا | موجودی اولیه، ریال |
|---|---|---|---|---|---:|
| demo1 | حساب روزمره | جاری | `0900000001001` | `IR360150000000900000001001` | 15,000,000,000 |
| demo1 | حساب اندوخته | پس‌انداز | `0900000001002` | `IR090150000000900000001002` | 12,000,000,000 |
| demo2 | حساب روزمره | جاری | `0900000002001` | `IR020150000000900000002001` | 18,000,000,000 |
| demo2 | حساب اندوخته | پس‌انداز | `0900000002002` | `IR720150000000900000002002` | 13,000,000,000 |

### کارت‌های اولیه و مشخصات آزمایشی

| کاربر | شماره کارت | شماره حساب متصل | CVV2 | expireYear | expireMonth |
|---|---|---|---|---|---|
| `demo1` | `5892109000010016` | `0900000001001` | `1234` | `12` | `12` |
| `demo1` | `5892109000010024` | `0900000001002` | `1234` | `12` | `12` |
| `demo2` | `5892109000020015` | `0900000002001` | `1234` | `12` | `12` |
| `demo2` | `5892109000020023` | `0900000002002` | `1234` | `12` | `12` |



این پنج عملیات اطلاعات هویتی و فهرست حساب/کارت را در اختیار مصرف‌کننده قرار می‌دهند. شماره سپرده، شبا، نوع سپرده و مانده‌ها از `get_customer_deposits` و شماره کارت از `get_my_cards` گرفته می‌شوند. صورتحساب وضعیت دفتر مالی جاری را می‌خواند؛ بعد از پرداخت یا انتقال، فهرست سپرده و صورتحساب را دوباره بخوانید. تغییر وضعیت کارت در بخش ۵ آمده است.

<a id="op-get_customer_info"></a>

### API 012 — دریافت اطلاعات مشتری

شناسه قرارداد: `get_customer_info`

اطلاعات هویتی و مشخصات مشتری بانک را از سرویس بانکی دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Bank/GetCustomerInfo` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** nationalCode باید با مالک توکن یکی باشد؛ فیلدهای اطلاعاتی ناموجود در fixture با مقادیر قالب محلی پر می‌شوند.

**رفتار و اثر بر وضعیت:** اطلاعات مشتری مصنوعی را با هویت مالک توکن ترکیب می‌کند؛ فیلدهای ناموجود با مقادیر خالی قرارداد پر می‌شوند.

**خطاهای محتمل محلی:** مالکیت نادرست، نبود نگاشت کارت، فیلتر پشتیبانی‌نشده یا صفحه/بازه نامعتبر؛ APIهای فهرست‌خوان با دسترسی معتبر ممکن است فهرست خالی برگردانند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی | CustomerInfo.pdf؛ صفحه 4؛ جدول 3؛ نام جدول: nationalCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CustomerInfo.pdf؛ صفحات 4, 5, 6, 7, 8 |
| `$.data.address` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدر س | CustomerInfo.pdf؛ صفحه 5؛ جدول 4؛ نام جدول: address |
| `$.data.postCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 5؛ جدول 4؛ نام جدول: postCode |
| `$.data.cellphoneNo` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 5؛ جدول 4؛ نام جدول: cellphoneNo |
| `$.data.createDate` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 5؛ جدول 4؛ نام جدول: createDate |
| `$.data.createBranchCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: createBranchCode |
| `$.data.cityName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: cityName |
| `$.data.email` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: email |
| `$.data.cellphoneNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: cellphoneNumber |
| `$.data.customerFullName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: customerFullName |
| `$.data.firstName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: firstName |
| `$.data.lastName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام خانوادگی | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: lastName |
| `$.data.latinFirstName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: latinFirstName |
| `$.data.latinLastName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: latinLastName |
| `$.data.fatherName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: fatherName |
| `$.data.latinFatherName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: latinFatherName |
| `$.data.nationalCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد ملی | CustomerInfo.pdf؛ صفحه 4؛ جدول 3؛ نام جدول: nationalCode |
| `$.data.birthDate` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: birthDate |
| `$.data.foreignNationalId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: foreignNationalId |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: serialNumber |
| `$.data.seriNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: seriNumber |
| `$.data.genderType` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: genderType |
| `$.data.customerTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | customer عنوان متنی | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: customerTitle |
| `$.data.latinCustomerTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | latinCustomer عنوان متنی | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: latinCustomerTitle |
| `$.data.degreeType` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: degreeType |
| `$.data.birthCertificateSerialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: birthCertificateSerialNumber |
| `$.data.birthCityName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: birthCityName |
| `$.data.birthCityCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: birthCityCode |
| `$.data.customerNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: customerNumber |
| `$.data.marriageType` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: marriageType |
| `$.data.identificationNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: identificationNumber |
| `$.data.customerType` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CustomerInfo.pdf؛ صفحه 6؛ جدول 1؛ نام جدول: customerType |

#### نکته قرارداد و حدود این شبیه‌سازی

- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S07](#source-s07) `CustomerInfo.pdf`، صفحات فیزیکی 4، 5، 6، 7، 8
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_customer_info`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_customer_deposits"></a>

### API 013 — دریافت فهرست سپرده‌های مشتری

شناسه قرارداد: `get_customer_deposits`

فهرست سپرده‌های مشتری شامل شماره حساب، شبا، نوع و وضعیت سپرده، موجودی و موجودی قابل برداشت را برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/Bank/GetCustomerDeposits` |
| محل ورودی | بدون بدنه و بدون query. برای alias احتمالی POST همین قرارداد، بدنه خالی یا {} و بدون رمز کافی است. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/Bank/v2/Bank/GetCustomerDeposits` | Get Deposit And Card List.pdf:4 |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** حساب‌ها از مالک Bearer خوانده می‌شوند؛ nationalCode برای این مسیر ورودی مستند نیست.

**رفتار و اثر بر وضعیت:** فهرست سپرده‌های مالک توکن و مانده‌های جاری آن‌ها را از وضعیت پایدار می‌خواند.

**خطاهای محتمل محلی:** مالکیت نادرست، نبود نگاشت کارت، فیلتر پشتیبانی‌نشده یا صفحه/بازه نامعتبر؛ APIهای فهرست‌خوان با دسترسی معتبر ممکن است فهرست خالی برگردانند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | فهرست اقلام خروجی؛ ساختار هر قلم در ردیف‌های فرزند آمده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام خروجی؛ ساختار هر قلم در ردیف‌های فرزند آمده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده/حساب موضوع درخواست. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].mainCustomerNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].depositTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].depositTypeTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].depositTypeNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].depositState` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].depositIban` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره شبای سپرده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].fullName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].openingDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].isLongTerm` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].isOmidBank` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].isDefault` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].isChequeReceivableAccount` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].balance` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مانده حساب. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |
| `$.data.items[].availableBalance` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مانده قابل برداشت. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 4, 5, 6 |

#### نکته قرارداد و حدود این شبیه‌سازی

- خلاصه سند فهرست سپرده POST و بخش تفصیلی MethodType=Get است. هر دو روش در مسیر یکسان ثبت شده‌اند؛ ورودی nationalCode برای این مسیر در سند وجود ندارد.

#### منابع اصلی و محل قرارداد

- [S10](#source-s10) `Get Deposit And Card List.pdf`، صفحات فیزیکی 4، 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_customer_deposits`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_my_cards"></a>

### API 014 — دریافت فهرست کارت‌های مشتری

شناسه قرارداد: `get_my_cards`

با کد ملی مشتری، فهرست کارت‌های متعلق به او و مشخصات نمایشی کارت‌ها را دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/UserData/GetMyCards` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/bank/v2/UserData/GetMyCards` | Get Deposit And Card List.pdf:4 |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** nationalCode باید با مالک Bearer یکی باشد. برای هر کارت، سپرده مرتبط و وضعیت از پاسخ خوانده شود.

**رفتار و اثر بر وضعیت:** فهرست کارت‌های مشتری را بدون فیلدهای داخلی امنیتی با پیشوند زیرخط برمی‌گرداند.

**خطاهای محتمل محلی:** مالکیت نادرست، نبود نگاشت کارت، فیلتر پشتیبانی‌نشده یا صفحه/بازه نامعتبر؛ APIهای فهرست‌خوان با دسترسی معتبر ممکن است فهرست خالی برگردانند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مشتری یا شخص مورد استعلام؛ باید در همان نقش ذکرشده در API استفاده شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: nationalCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | فهرست اقلام خروجی؛ ساختار هر قلم در ردیف‌های فرزند آمده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام خروجی؛ ساختار هر قلم در ردیف‌های فرزند آمده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].cardNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت؛ شناسه متنی است و صفرهای ابتدایی باید حفظ شوند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده/حساب موضوع درخواست. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].isOmidBank` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].isDefault` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].limitedStaticPinActivated` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].otpActivated` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].staticPinActivated` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].colorId` | اصلی | `unspecified JSON` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].colorName` | اصلی | `unspecified JSON` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].state` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | وضعیت رکورد در همین خدمت. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |
| `$.data.items[].expireDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Get Deposit And Card List.pdf؛ صفحات 6, 7, 8, 9 |

#### نکته قرارداد و حدود این شبیه‌سازی

- برای colorId و colorName فقط نمونه null وجود دارد و نوع دقیق ارائه نشده است؛ قرارداد محلی نوعی را از خود فرض نمی‌کند.

#### منابع اصلی و محل قرارداد

- [S10](#source-s10) `Get Deposit And Card List.pdf`، صفحات فیزیکی 6، 7، 8، 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_my_cards`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-convert_card_number_to_iban"></a>

### API 015 — تبدیل شماره کارت به شبا

شناسه قرارداد: `convert_card_number_to_iban`

شماره کارت ورودی را به شبا و مشخصات مرتبط در خروجی مستند تبدیل می‌کند؛ این عملیات انتقال وجه انجام نمی‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Bank/ConvertCardNumberToIban` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/v2/Bank/ConvertCardNumberToIban` | تبدیل شبا.pdf:5 |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** کارت باید نگاشت معلوم کارت به سپرده/شبا در داده آزمایشی داشته باشد. این endpoint شبا را برای هر شماره کارت دلخواه محاسبه نمی‌کند.

**رفتار و اثر بر وضعیت:** فقط نگاشت کارت و سپرده موجود در داده‌های آزمایشی را می‌خواند؛ برای مقصد بیرونی ناشناخته شبا استنتاج نمی‌کند.

**خطاهای محتمل محلی:** مالکیت نادرست، نبود نگاشت کارت، فیلتر پشتیبانی‌نشده یا صفحه/بازه نامعتبر؛ APIهای فهرست‌خوان با دسترسی معتبر ممکن است فهرست خالی برگردانند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["cardNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.cardNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت | تبدیل شبا.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: cardNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | تبدیل شبا.pdf؛ صفحات 4, 5, 6 |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | تبدیل شبا.pdf؛ صفحه 5؛ جدول 5؛ نام جدول: depositNumber |
| `$.data.iban` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره شبا | تبدیل شبا.pdf؛ صفحه 5؛ جدول 5؛ نام جدول: iban |

#### نکته قرارداد و حدود این شبیه‌سازی

- مسیر تبدیل کارت به شبا در نام API با /Bank شروع می‌شود و در نمونه بدون آن است؛ هر دو مسیر صریح ثبت شده‌اند.
- فقط نگاشت معلوم fixture؛ برای شماره کارت بیرونی دلخواه تبدیل معتبر ایجاد نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S18](#source-s18) `تبدیل شبا.pdf`، صفحات فیزیکی 4، 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `convert_card_number_to_iban`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_categorized_transaction_report"></a>

### API 016 — صورتحساب دسته‌بندی‌شده سپرده

شناسه قرارداد: `get_categorized_transaction_report`

گردش سپرده را با فیلترهای ورودی و صفحه‌بندی دریافت می‌کند؛ شامل رکوردهای تراکنش و اطلاعات لازم برای نمایش صورتحساب است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Bank/GetCategorizedTransactionReport` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** depositNumber متعلق به مشتری باشد. فیلترهای تعریف‌شده و صفحه صفرم را به‌کار ببرید؛ actionType به شکل object و preDefinedDateSearch غیرnull تفسیر بانکی تأییدشده ندارند.

**رفتار و اثر بر وضعیت:** گردش حساب مالک توکن را با بازه تاریخ، نوع برداشت/واریز، شناسه و شرح فیلتر و صفحه‌بندی می‌کند. مبلغ ردیف برداشت اصل مبلغ به‌علاوه کارمزد و مبلغ واریز مقصد اصل مبلغ است؛ بنابراین عدد صورتحساب با تغییر مانده تطبیق دارد. فیلتر پیش‌تعریف‌شده ناشناخته رد می‌شود.

**خطاهای محتمل محلی:** مالکیت نادرست، نبود نگاشت کارت، فیلتر پشتیبانی‌نشده یا صفحه/بازه نامعتبر؛ APIهای فهرست‌خوان با دسترسی معتبر ممکن است فهرست خالی برگردانند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["depositNumber", "payId", "description", "pageSize", "pageNumber", "fromDate", "toDate", "actionType", "preDefinedDateSearch"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: depositNumber |
| `$.payId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی پرداخت | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: payId |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: description |
| `$.pageSize` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد در هر صفحه | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: pageSize |
| `$.pageNumber` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره صفحه | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: pageNumber |
| `$.fromDate` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | از تاریخ (Timestamp) | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: fromDate |
| `$.toDate` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تا تاریخ (Timestamp) | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: toDate |
| `$.actionType` | اصلی | `object \| integer enum [0, 1] \| null` | بله | بله | anyOf[2].enum=[0,1] | در اجرای محلی null=بدون فیلتر، 0=واریز و 1=برداشت است. شاخه object در سند مدل داخلی ندارد؛ با وجود پذیرش ساختاری schema، handler آن را رد می‌کند. | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: actionType |
| `$.preDefinedDateSearch` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فیلتر تاریخ از پیش تعریف‌شده؛ مدل داخلی و enum بانک نامشخص است. در این نسخه فقط null اجرا می‌شود و بازه از fromDate/toDate گرفته می‌شود. | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: preDefinedDateSearch |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول CategorizedBillStatementsByAccountNumberResponse) | صورتحساب.docx؛ جدول 8؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول CategorizedBillStatementByAccountNumber | صورتحساب.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول CategorizedBillStatementByAccountNumber | صورتحساب.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: items |
| `$.data.items[].balanceAmount` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مانده بعد از ردیف صورتحساب. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: balanceAmount |
| `$.data.items[].bed` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مبلغ برداشت ردیف به صورت رشته؛ در دفتر محلی اصل مبلغ به‌علاوه کارمزد است تا با کاهش مانده مطابقت کند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: bed |
| `$.data.items[].bes` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مبلغ واریز ردیف به صورت رشته؛ مقصد انتقال، اصل مبلغ را دریافت می‌کند و کارمزد مبدأ به آن اضافه نمی‌شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: bes |
| `$.data.items[].transactionDate` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تاریخ تراکنش. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: transactionDate |
| `$.data.items[].transactionTime` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | زمان تراکنش. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: transactionTime |
| `$.data.items[].sideNationalCode` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: sideNationalCode |
| `$.data.items[].docNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سند تراکنش. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: docNumber |
| `$.data.items[].operatorCode` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: operatorCode |
| `$.data.items[].specialNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: specialNumber |
| `$.data.items[].optionalDescription` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: optionalDescription |
| `$.data.items[].sideImd` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: sideImd |
| `$.data.items[].terminalNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: terminalNumber |
| `$.data.items[].acquirerImd` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: acquirerImd |
| `$.data.items[].sideCardNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: sideCardNumber |
| `$.data.items[].pursuitNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره پیگیری. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: pursuitNumber |
| `$.data.items[].sideName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: sideName |
| `$.data.items[].sideAccountNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: sideAccountNumber |
| `$.data.items[].rrn` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره مرجع/پیگیری شبکه پرداخت. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: rrn |
| `$.data.items[].acquireCode` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: acquireCode |
| `$.data.items[].acquireName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: acquireName |
| `$.data.items[].cardNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره کارت | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: cardNumber |
| `$.data.items[].sequenceCounter` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: sequenceCounter |
| `$.data.items[].transferMoneyBillNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: transferMoneyBillNumber |
| `$.data.items[].bankName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام بانک | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: bankName |
| `$.data.items[].transactionSideDestDepositNum` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: transactionSideDestDepositNum |
| `$.data.items[].transactionSideFirstName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: transactionSideFirstName |
| `$.data.items[].bankCode` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد بانک | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: bankCode |
| `$.data.items[].srcCardNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: srcCardNumber |
| `$.data.items[].chequeNumbers` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: chequeNumbers |
| `$.data.items[].terminalCode` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: terminalCode |
| `$.data.items[].transactionChannel` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: transactionChannel |
| `$.data.items[].secondaryBillSerialNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: secondaryBillSerialNumber |
| `$.data.items[].transactionSideLastName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 8؛ جدول 1؛ نام جدول: transactionSideLastName |
| `$.data.items[].destDepositNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 8؛ جدول 1؛ نام جدول: destDepositNumber |
| `$.data.items[].transactionSideSrcDepositNum` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 8؛ جدول 1؛ نام جدول: transactionSideSrcDepositNum |
| `$.data.items[].eventTypeName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 8؛ جدول 1؛ نام جدول: eventTypeName |
| `$.data.hasMoreItem` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وجود صفحه‌ی بعد | صورتحساب.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: hasMoreItem |
| `$.data.currency` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | ارز | صورتحساب.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: currency |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: depositNumber |
| `$.data.payId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی پرداخت | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: payId |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: description |
| `$.data.billItemShareText` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: billItemShareText |
| `$.data.fromDate` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | از تاریخ (Timestamp) | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: fromDate |
| `$.data.toDate` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | تا تاریخ (Timestamp) | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: toDate |
| `$.data.actionType` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | نوع تراکنش (واریز/برداشت) | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: actionType |
| `$.data.maxTimeFrameLimit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: maxTimeFrameLimit |
| `$.data.preDefinedDateSearch` | اصلی | `object` | بله | خیر | additionalProperties=false | بازه‌ی زمانی از پیش تعریف‌شده | صورتحساب.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: preDefinedDateSearch |
| `$.data.preDefinedDateSearch.title` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان | صورتحساب.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: title |
| `$.data.preDefinedDateSearch.value` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | صورتحساب.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: value |

#### نکته قرارداد و حدود این شبیه‌سازی

- actionType در درخواست object/null و در خروجی enum صفر/یک است. نگاشت preDefinedDateSearch ارائه نشده؛ پذیرش و تفسیر این فیلترها باید از سیاست محلی تفکیک شود.
- مبدأ صفحه‌بندی، معنای pageSize=0 و واحد زمان در سند روشن نیست. صفحه صفرم، اندازه پیش‌فرض ۲۰ و ثانیه Unix سیاست محلی هستند.
- actionType شیء و preDefinedDateSearch غیرnull پذیرفته نمی‌شوند؛ زمان یونیکس ثانیه و صفحه صفرم قرارداد محلی هستند.

#### منابع اصلی و محل قرارداد

- [S20](#source-s20) `صورتحساب.pdf`، صفحات فیزیکی 4، 5، 6، 7، 8، 9، 10
- [S19](#source-s19) `صورتحساب.docx`، بخش `GetCategorizedTransactionReport / all request and response tables`
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_categorized_transaction_report`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="group-transfers"></a>

## ۳. انتقال وجه: کارت، حساب، ساتنا، پایا، پل و موبایل

### شروع عملی: انتخاب روش انتقال و شناسه‌های مرحله‌ای

برای نمایش روش‌ها و محدودیت‌های موجود، `get_transfer_limits` را با `sourceDepositNumber` و برای بررسی مبلغ/مقصد، `validate_smart_transfer` را صدا بزنید. نتیجهٔ اعتبارسنجی ممکن است یک روش را غیرمجاز نشان دهد؛ وجود روش در پاسخ، به معنی مجازبودن آن برای هر مبلغ و ساعت نیست. سقف‌ها، کارمزدها و تقویم `sepah-demo-v2` دادهٔ آزمایشی‌اند و نباید نرخ رسمی بانک تلقی شوند.

| مسیر کاری | ترتیب فراخوانی |
|---|---|
| بین حساب‌های خود | `transfer_to_own` |
| انتقال داخلی به دیگری | `transfer_to_other_step1` → `transfer_to_other_step2` → `transfer_to_other_step3` |
| کارت به کارت | `inquiry_destination_card` → `get_withdraw_payment_token` → `send_harim_otp` → `card_transfer` |
| کارت به کارت هوشمند | `validate_smart_transfer` → انتخاب reference روش کارت → `get_withdraw_payment_token` → `send_smart_harim_otp` → `smart_card_transfer` |
| پایا | `paya` → `approve_paya` |
| ساتنا | `satna` → `approve_satna` |
| پل | `pol` → `approve_pol` |
| انتقال با شماره موبایل | دریافت/تنظیم وضعیت و سپرده از APIهای موبایل؛ این مجموعه قرارداد مستقل و مستندی برای انتقال نهایی وجه به شماره موبایل اضافه نمی‌کند |

**شناسهٔ مرحلهٔ قبل را از پاسخ همان درخواست بردارید.** `tracker`، `transactionTransferId`، `transactionToken` و `referenceNumber` جایگزین یکدیگر نیستند. تمام مراحل یک انتقال را با نشست همان کاربر ادامه دهید.

### مثال انتقال داخلی از demo1 به demo2

این نمونه واقعاً ماندهٔ حساب‌های آزمایشی را تغییر می‌دهد:

```python
from client.bank_client import BankClient

with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    inquiry = bank.call("transfer_to_other_step1", {
        "destinationDescription": "دریافت آزمایشی",
        "destinationDepositNumber": "0900000002001",
        "sourceDescription": "انتقال آزمایشی تیم",
        "sourceDepositNumber": "0900000001001",
        "amount": 100000
    })["data"]
    step2 = bank.call("transfer_to_other_step2", {
        "transactionTransferId": inquiry["transactionTransferId"]
    })["data"]
    result = bank.call("transfer_to_other_step3", {
        "tracker": step2["tracker"], "otp": "123456", "reasonCode": "1"
    })["data"]
    print(result)
    print(bank.call("get_transaction_detail", {
        "transactionId": int(result["transactionId"])
    })["data"])
```

در تنظیم این بسته، مبلغ100000 و کارمزد1700 از مبدأ کم می‌شود و100000 به مقصد می‌رسد. پاسخ موفق مرحلهٔ استعلام یا ارسال OTP به معنی انتقال وجه نیست؛ رسید مرحلهٔ نهایی را بررسی کنید.

دو عملیات روی مسیر `POST /Bank/v2/Transfer/TransferToOtherStep1` مستند شده‌اند. بدنهٔ دارای `pan/serviceType` عملیات فهرست سپرده و کارت را انتخاب می‌کند؛ بدنهٔ شامل حساب مبدأ، مقصد و مبلغ، استعلام انتقال داخلی است. این دو مدل را در یک JSON ادغام نکنید.

### مثال انتقال بین دو حساب خود

```python
with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    result = bank.call("transfer_to_own", {
        "sourceAccount": "0900000001001", "sourceComment": "جابجایی آزمایشی",
        "destinationAccount": "0900000001002", "destinationComment": "پس‌انداز آزمایشی",
        "reasonCode": "1", "amount": 100000
    })["data"]
    print(result)
```

### مثال کارت به کارت

```python
with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    source = "5892109000010016"
    destination = "5892109000020015"
    value = 100000
    reference = bank.call("inquiry_destination_card", {
        "nationalCode": bank.national_code, "pan": source,
        "destinationPan": destination
    })["data"]["referenceNumber"]
    payment = bank.call("get_withdraw_payment_token", {
        "nationalCode": bank.national_code, "code": reference,
        "serviceId": 7, "amount": value
    })["data"]
    bank.call("send_harim_otp", {
        "nationalCode": bank.national_code, "pan": source,
        "destinationPan": destination, "amount": value,
        "otpActionType": 46, "cardAcceptorName": "LOCAL BANK SIMULATOR"
    })
    result = bank.call("card_transfer", {
        "nationalCode": bank.national_code, "pan": source, "destinationPan": destination,
        "pin": "123456", "cvv2": "1234", "expireYear": "12", "expireMonth": "12",
        "transactionToken": payment["transactionToken"], "referenceNumber": reference,
        "serviceId": 7, "saveDestinationCard": True, "amount": value,
        "destinationCardName": "سپیده نیک‌پی", "description": "کارت به کارت آزمایشی"
    })["data"]
    print(result)
```

`serviceId=7`، `otpActionType=46` و `reasonCode="1"` در نمونه‌ها مقادیر پروفایل آزمایشی‌اند. تمام چهار کارت آزمایشی CVV2=1234 و expireYear=12 و expireMonth=12 دارند. در همین پروفایل کارمزد کارت به کارت2600 ریال است؛ پاسخ سقف و اعتبارسنجی مرجع عملیاتی کلاینت است.

برای پایا/ساتنا/پل، ابتدا مدل مربوط را طبق جدول API بفرستید و سپس `tracker` پاسخ را با OTP به approve همان روش بدهید. املای `receiverName` در پل و `recieverName` در پایا/ساتنا متفاوت است و باید عین قرارداد بماند. پذیرش و وضعیت محلی این شبیه‌ساز، تسویهٔ شبکهٔ واقعی بین‌بانکی را اثبات نمی‌کند.

تکرار تأیید نهایی با همان زمینهٔ انتقال یا payment token در مسیرهای مربوط، رسید قبلی را بازیابی می‌کند؛ اما دو درخواست مستقل `transfer_to_own` بدون headerهای پیگیری، دو انتقال هستند. برای timeout درخواست مالی و نتیجهٔ نامعلوم، افزونهٔ پیگیری انتهای راهنما را ببینید و درخواست تازه را خودکار ایجاد نکنید.



برای کارت‌به‌کارت ابتدا مقصد را استعلام کنید، `referenceNumber` را در `code` دریافت توکن پرداخت بفرستید، OTP را برای همان کارت‌ها و مبلغ بگیرید و سپس انتقال را ثبت کنید. در انتقال داخلی به دیگری، شناسه مرحله اول به مرحله دوم و `tracker` مرحله دوم به مرحله سوم می‌رود. ساتنا، پایا و پل هرکدام یک ثبت اولیه و یک تأیید دارند. انتقال بین حساب‌های خود یک فراخوانی مستقل است.

مبلغ و کارمزد براساس پروفایل آزمایشی فعال کنترل می‌شوند. موفقیت نهایی، دفتر و مانده محلی را به‌صورت اتمیک تغییر می‌دهد؛ شبکه‌های بیرونی و چرخه تسویه بانکی اجرا نمی‌شوند. برداشت مبدأ برابر اصل مبلغ به‌علاوه کارمزد و واریز مقصد برابر اصل مبلغ است. مبلغ نمایشی ردیف برداشت صورتحساب نیز شامل کارمزد است تا با اختلاف مانده تطبیق داشته باشد. سقف و کارمزد پروفایل آزمایشی را از پاسخ اعتبارسنجی/سقف بخوانید، نه از یک عدد ثابت در برنامه.

دو عملیات «فهرست سپرده و کارت انتقال» و «مرحله اول انتقال به دیگری» روی یک method/path تعریف شده‌اند. بدنه دقیق و بدون فیلد اضافی، یکی از دو مدل را انتخاب می‌کند. مسیرهای انتقال موبایلی تنظیم اتصال موبایل به سپرده هستند؛ خودشان وجه جابه‌جا نمی‌کنند.

<a id="op-inquiry_destination_card"></a>

### API 017 — استعلام اطلاعات کارت مقصد

شناسه قرارداد: `inquiry_destination_card`

پیش از کارت‌به‌کارت، اطلاعات مقصد کارت و مرجع لازم برای ادامه جریان را استعلام می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Card/InquiryDestinationCard` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** pan کارت متعلق به مشتری و destinationPan مقصد شناخته‌شده آزمایشی باشد. referenceNumber خروجی به همان گروه نشست و دو کارت وابسته است؛ کنترل فعال بودن کارت برای برداشت نهایی نیز انجام می‌شود.

**رفتار و اثر بر وضعیت:** مالکیت کارت مبدأ و وجود مقصد مصنوعی را بررسی و نام مقصد همراه مرجع پنج‌دقیقه‌ای صادر می‌کند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode", "pan", "destinationPan"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مشتری یا شخص مورد استعلام؛ باید در همان نقش ذکرشده در API استفاده شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: nationalCode |
| `$.pan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مبدأ یا کارت مورد عمل، برحسب کاربرد API. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: pan |
| `$.destinationPan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مقصد انتقال. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: destinationPan |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحات 6, 7 |
| `$.data.destinationCardInfo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CardTransfer.pdf؛ صفحه 7؛ جدول 2؛ نام جدول: destinationCardInfo |
| `$.data.referenceNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره مرجع مرحله استعلام/پرداخت قبلی. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 7؛ جدول 2؛ نام جدول: referenceNumber |

#### منابع اصلی و محل قرارداد

- [S01](#source-s01) `CardTransfer.pdf`، صفحات فیزیکی 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_destination_card`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_withdraw_payment_token"></a>

### API 018 — دریافت کلید پرداخت

شناسه قرارداد: `get_withdraw_payment_token`

توکن لازم برای برداشت یا پرداخت را برای زمینه پرداخت مشخص دریافت می‌کند؛ این مرحله به‌تنهایی معادل تسویه یا انتقال وجه نیست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Transaction/v2/Transaction/GetWithdrawPaymentToken` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** code همان referenceNumber استعلام مقصدِ تازه و همان نشست باشد؛ amount و serviceId را برای انتقال نهایی ثابت نگه دارید.

**رفتار و اثر بر وضعیت:** از استعلام قبلی کارت، توکن پرداخت مقید به نشست، مبلغ، serviceId و referenceNumber با اعتبار ۱۲۰ ثانیه می‌سازد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode", "code", "serviceId", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مشتری یا شخص مورد استعلام؛ باید در همان نقش ذکرشده در API استفاده شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: nationalCode |
| `$.code` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دریافتی از سرویس قبلی | CardTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: code |
| `$.serviceId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه سرویس | CardTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: serviceId |
| `$.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ عملیات؛ در شبیه‌ساز مبالغ پولی به ریال و در عمل به‌صورت عدد صحیح پردازش می‌شوند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحات 4, 5 |
| `$.data.transactionToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تراکنش که از مرحله آماده‌سازی پرداخت دریافت می‌شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 5؛ جدول 3؛ نام جدول: transactionToken |
| `$.data.serviceId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه سرویس | CardTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: serviceId |
| `$.data.productId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه محصول در پاسخ سرویس. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 5؛ جدول 3؛ نام جدول: productId |
| `$.data.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ عملیات؛ در شبیه‌ساز مبالغ پولی به ریال و در عمل به‌صورت عدد صحیح پردازش می‌شوند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: amount |
| `$.data.expTime` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | زمان انقضای کلید/توکن پرداخت. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 5؛ جدول 3؛ نام جدول: expTime |

#### نکته قرارداد و حدود این شبیه‌سازی

- الزام یا اختیاری‌بودن بیشتر فیلدهای دریافت کلید پرداخت صریح نیست. required در schema برای این موارد تصمیم محافظه‌کارانه محلی است.

#### منابع اصلی و محل قرارداد

- [S01](#source-s01) `CardTransfer.pdf`، صفحات فیزیکی 4، 5
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_withdraw_payment_token`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-send_harim_otp"></a>

### API 019 — ارسال رمز پویای کارت

شناسه قرارداد: `send_harim_otp`

در جریان کارت‌به‌کارت برای کارت مبدأ رمز پویای حریم درخواست می‌کند؛ نوع عملیات کارت‌به‌کارت در سند ۴۶ است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Card/SendHarimOtp` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مبدأ متعلق به مشتری، مقصد شناخته‌شده و amount مثبت باشد؛ مقدار عملیاتی otpActionType در این بسته 46 است. OTP به این مبدأ، مقصد و مبلغ مقید می‌شود.

**رفتار و اثر بر وضعیت:** رمز یکبارمصرف را به کارت مبدأ، مقصد و مبلغ مقید می‌کند؛ برای کارت‌به‌کارت otpActionType=46 لازم است.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode", "pan", "destinationPan", "amount", "otpActionType"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مشتری یا شخص مورد استعلام؛ باید در همان نقش ذکرشده در API استفاده شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: nationalCode |
| `$.pan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مبدأ یا کارت مورد عمل، برحسب کاربرد API. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: pan |
| `$.destinationPan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مقصد انتقال. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: destinationPan |
| `$.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ عملیات؛ در شبیه‌ساز مبالغ پولی به ریال و در عمل به‌صورت عدد صحیح پردازش می‌شوند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: amount |
| `$.otpActionType` | اصلی | `integer` | بله | خیر | const=46 | برای کارت به کارت عدد 46 ارسال گردد | CardTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: otpActionType |
| `$.cardAcceptorName` | اصلی | `string` | خیر | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CardTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: cardAcceptorName |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحات 8, 9 |

#### منابع اصلی و محل قرارداد

- [S01](#source-s01) `CardTransfer.pdf`، صفحات فیزیکی 8، 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_harim_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-card_transfer"></a>

### API 020 — انتقال کارت به کارت

شناسه قرارداد: `card_transfer`

با اطلاعات کارت، مقصد، مبلغ، رمز پویا و مرجع‌های مراحل قبل، انتقال کارت‌به‌کارت را ثبت می‌کند و شناسه پیگیری می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Card/CardTransfer` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** استعلام مقصد، transactionToken معتبر پرداخت و OTP همان کارت‌ها/مبلغ لازم‌اند. CVV2 و تاریخ انقضای کارت آزمایشی، مبلغ، serviceId و referenceNumber باید تطبیق داشته باشند؛ مانده باید اصل مبلغ و کارمزد را پوشش دهد.

**رفتار و اثر بر وضعیت:** توکن پرداخت، مرجع استعلام، CVV2، انقضا، رمز یکبارمصرف، مالکیت و حدود مبلغ را بررسی و برداشت/واریز اتمیک ثبت می‌کند؛ تکرار همان توکن با ورودی یکسان اثر مالی دوباره ندارد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode", "pan", "destinationPan", "pin", "cvv2", "expireMonth", "expireYear", "transactionToken", "referenceNumber", "serviceId", "saveDestinationCard", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مشتری یا شخص مورد استعلام؛ باید در همان نقش ذکرشده در API استفاده شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 10؛ جدول 2؛ نام جدول: nationalCode |
| `$.pan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مبدأ یا کارت مورد عمل، برحسب کاربرد API. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 10؛ جدول 2؛ نام جدول: pan |
| `$.destinationPan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مقصد انتقال. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 10؛ جدول 2؛ نام جدول: destinationPan |
| `$.pin` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز کارت/رمز پویای مورد نیاز برای انجام انتقال. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: pin |
| `$.cvv2` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد CVV2 کارت. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: cvv2 |
| `$.expireMonth` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ماه انقضای کارت در قالب متنی قرارداد. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: expireMonth |
| `$.expireYear` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سال انقضای کارت در قالب متنی قرارداد. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: expireYear |
| `$.transactionToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | Required ( شناسه توکن دریافتی از سرویس getwithdrawpatmenttoken) | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: transactionToken |
| `$.referenceNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره مرجع مرحله استعلام/پرداخت قبلی. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: referenceNumber |
| `$.serviceId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه سرویس | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: serviceId |
| `$.saveDestinationCard` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | آیا کارت مقصد در فهرست مقصدهای ذخیره‌شده نگهداری شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: saveDestinationCard |
| `$.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ عملیات؛ در شبیه‌ساز مبالغ پولی به ریال و در عمل به‌صورت عدد صحیح پردازش می‌شوند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 10؛ جدول 2؛ نام جدول: amount |
| `$.destinationCardName` | اصلی | `string` | خیر | خیر | در schema قید بیشتری ثبت نشده | عنوان دلخواه برای کارت مقصد ذخیره‌شده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: destinationCardName |
| `$.description` | اصلی | `string` | خیر | خیر | در schema قید بیشتری ثبت نشده | توضیح مرتبط با عملیات یا فیلتر توضیحات، مطابق کاربرد سرویس. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 11؛ جدول 1؛ نام جدول: description |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحات 10, 11, 12 |
| `$.data.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه تراکنش ثبت‌شده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 12؛ جدول 2؛ نام جدول: transactionId |
| `$.data.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه پیگیری عملیات. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 12؛ جدول 2؛ نام جدول: tracker |

#### منابع اصلی و محل قرارداد

- [S01](#source-s01) `CardTransfer.pdf`، صفحات فیزیکی 10، 11، 12
- قرارداد اجرایی: `contracts/operations.json`، ردیف `card_transfer`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `card_transfer`.

---

<a id="op-get_transaction_detail"></a>

### API 021 — دریافت جزئیات تراکنش

شناسه قرارداد: `get_transaction_detail`

با شناسه تراکنش، جزئیات نتیجه پرداخت یا انتقال را دریافت می‌کند و برای پیگیری و نمایش رسید به کار می‌رود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Transaction/v2/Transaction/Detail` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** transactionId از رسید قبلی باشد؛ فقط صادرکننده یا دریافت‌کننده‌ای که ردیف دفتر همان تراکنش را دارد به رسید دسترسی دارد.

**رفتار و اثر بر وضعیت:** رسید تراکنش قابل دسترس برای مالک یا دریافت‌کننده همان ردیف دفتر را به شکل items برمی‌گرداند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["transactionId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه تراکنش ثبت‌شده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 13؛ جدول 2؛ نام جدول: transactionId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحات 13, 14, 15؛ سایر منابع در انتهای همین API |
| `$.data.items` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | فهرست اقلام خروجی؛ ساختار هر قلم در ردیف‌های فرزند آمده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: items |
| `$.data.items[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام خروجی؛ ساختار هر قلم در ردیف‌های فرزند آمده است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | CardTransfer.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: items |
| `$.data.items[].key` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CardTransfer.pdf؛ صفحه 14؛ جدول 3؛ نام جدول: key |
| `$.data.items[].translateKey` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CardTransfer.pdf؛ صفحه 14؛ جدول 3؛ نام جدول: translateKey |
| `$.data.items[].value` | اصلی | `unspecified JSON` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CardTransfer.pdf؛ صفحات 13, 14, 15؛ سایر منابع در انتهای همین API |
| `$.data.items[].dataType` | اصلی | `integer enum [1, 2, 3, 4]` | بله | خیر | enum=[1,2,3,4] | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | CardTransfer.pdf؛ صفحات 13, 14, 15؛ سایر منابع در انتهای همین API |

#### منابع اصلی و محل قرارداد

- [S01](#source-s01) `CardTransfer.pdf`، صفحات فیزیکی 13، 14، 15
- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 42، 43، 44
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_transaction_detail`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_transfer_deposit_and_card_list"></a>

### API 022 — فهرست سپرده و کارت مجاز برای انتقال؛ مدل pan/serviceType

شناسه قرارداد: `get_transfer_deposit_and_card_list`

قرارداد صفحه ۵ انتقال هوشمند برای دریافت مجموعه سپرده/کارت با pan و serviceType است؛ همین مسیر در بخش دیگری از سند برای مرحله اول انتقال استفاده شده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/TransferToOtherStep1` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فقط مدل pan/serviceType را بفرستید. این مدل با مدل مبلغ و سپرده‌های مرحله اول انتقال متفاوت است؛ ترکیب دو مدل معتبر نیست.

**رفتار و اثر بر وضعیت:** کارت مبدأ را اعتبارسنجی و همه سپرده‌های مشتری را همراه کارت مرتبط برمی‌گرداند؛ serviceType در انتخاب فهرست اثر داده نمی‌شود.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["pan"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.pan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مبدأ یا کارت مورد عمل، برحسب کاربرد API. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: pan |
| `$.serviceType` | اصلی | `integer enum [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]` | خیر | خیر | enum=[1,2,3,4,5,6,7,8,9,10] | نوع خدمت؛ مقادیر معتبر و معنای آن فقط طبق توضیح همین API معتبر است. نام در جدول سند: ServiceType؛ نام مصرفی این schema: serviceType. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 5؛ جدول 1؛ نام جدول: ServiceType |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 5, 6, 7 |
| `$.data.omidCardTypeId` | اصلی | `integer` | خیر | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: omidCardTypeId |
| `$.data.openAccountDepositCode` | اصلی | `integer` | خیر | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: openAccountDepositCode |
| `$.data.depositItems` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | 4 جدول شماره | SmartTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: depositItems |
| `$.data.depositItems[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | 4 جدول شماره | SmartTransfer.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: depositItems |
| `$.data.depositItems[].depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده/حساب موضوع درخواست. نام در جدول سند: DepositNumber؛ نام مصرفی این schema: depositNumber. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositNumber |
| `$.data.depositItems[].mainCustomerNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: MainCustomerNumber؛ نام مصرفی این schema: mainCustomerNumber. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: MainCustomerNumber |
| `$.data.depositItems[].depositTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositTitle؛ نام مصرفی این schema: depositTitle. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositTitle |
| `$.data.depositItems[].depositTypeTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositTypeTitle؛ نام مصرفی این schema: depositTypeTitle. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositTypeTitle |
| `$.data.depositItems[].depositTypeNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositTypeNumber؛ نام مصرفی این schema: depositTypeNumber. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositTypeNumber |
| `$.data.depositItems[].depositState` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositState؛ نام مصرفی این schema: depositState. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositState |
| `$.data.depositItems[].depositIban` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره شبای سپرده. نام در جدول سند: DepositIban؛ نام مصرفی این schema: depositIban. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositIban |
| `$.data.depositItems[].currency` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | واحد پول؛ شبیه‌ساز از IRR استفاده می‌کند. نام در جدول سند: Currency؛ نام مصرفی این schema: currency. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: Currency |
| `$.data.depositItems[].fullName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: FullName؛ نام مصرفی این schema: fullName. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: FullName |
| `$.data.depositItems[].openingDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: OpeningDate؛ نام مصرفی این schema: openingDate. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: OpeningDate |
| `$.data.depositItems[].cardNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت؛ شناسه متنی است و صفرهای ابتدایی باید حفظ شوند. نام در جدول سند: CardNumber؛ نام مصرفی این schema: cardNumber. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: CardNumber |
| `$.data.depositItems[].cardExpireYear` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: CardExpireYear؛ نام مصرفی این schema: cardExpireYear. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: CardExpireYear |
| `$.data.depositItems[].cardExpireMonth` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: CardExpireMonth؛ نام مصرفی این schema: cardExpireMonth. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: CardExpireMonth |
| `$.data.depositItems[].depositStatusPersian` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositStatusPersian؛ نام مصرفی این schema: depositStatusPersian. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositStatusPersian |
| `$.data.depositItems[].cardStatusPersian` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: CardStatusPersian؛ نام مصرفی این schema: cardStatusPersian. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: CardStatusPersian |
| `$.data.depositItems[].depositGroupPersian` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositGroupPersian؛ نام مصرفی این schema: depositGroupPersian. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositGroupPersian |
| `$.data.depositItems[].openingDateSecond` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: OpeningDateSecond؛ نام مصرفی این schema: openingDateSecond. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: OpeningDateSecond |
| `$.data.depositItems[].isLongTerm` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: IsLongTerm؛ نام مصرفی این schema: isLongTerm. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: IsLongTerm |
| `$.data.depositItems[].isOmidBank` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: IsOmidBank؛ نام مصرفی این schema: isOmidBank. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: IsOmidBank |
| `$.data.depositItems[].isDefault` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: IsDefault؛ نام مصرفی این schema: isDefault. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: IsDefault |
| `$.data.depositItems[].isChequeReceivableAccount` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: IsChequeReceivableAccount؛ نام مصرفی این schema: isChequeReceivableAccount. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: IsChequeReceivableAccount |
| `$.data.depositItems[].mobileTransfer` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: MobileTransfer؛ نام مصرفی این schema: mobileTransfer. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: MobileTransfer |
| `$.data.depositItems[].cardTypeResponse` | اصلی | `unspecified JSON` | خیر | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: CardTypeResponse؛ نام مصرفی این schema: cardTypeResponse. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: CardTypeResponse |
| `$.data.depositItems[].depositStatus` | اصلی | `unspecified JSON` | خیر | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositStatus؛ نام مصرفی این schema: depositStatus. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositStatus |
| `$.data.depositItems[].cardStatus` | اصلی | `unspecified JSON` | خیر | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: CardStatus؛ نام مصرفی این schema: cardStatus. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: CardStatus |
| `$.data.depositItems[].depositGroup` | اصلی | `unspecified JSON` | خیر | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DepositGroup؛ نام مصرفی این schema: depositGroup. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: DepositGroup |
| `$.data.depositItems[].balance` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مانده حساب. نام در جدول سند: Balance؛ نام مصرفی این schema: balance. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: Balance |
| `$.data.depositItems[].availableBalance` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مانده قابل برداشت. نام در جدول سند: AvailableBalance؛ نام مصرفی این schema: availableBalance. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: AvailableBalance |

#### نکته قرارداد و حدود این شبیه‌سازی

- صفحات ۵ تا ۷ و ۱۱ تا ۱۳ انتقال هوشمند، دو قرارداد متفاوت را به POST /Bank/v2/Transfer/TransferToOtherStep1 نسبت داده‌اند. در فهرست عملیات دو ردیف ولی از نظر مسیر یک endpoint است.
- برای برخی فیلدهای bit در سند انتقال، مقدارها و معنای دقیق تعریف نشده است؛ نباید خودکار boolean فرض شوند.
- serviceType دارای enum مستند است ولی در handler فیلتر نمی‌شود؛ الگوریتم دقیق بانک هم در سند نیامده است.

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 5، 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_transfer_deposit_and_card_list`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-validate_smart_transfer"></a>

### API 023 — اعتبارسنجی انتقال هوشمند

شناسه قرارداد: `validate_smart_transfer`

مبدأ، مقصد و مبلغ را بررسی می‌کند و اطلاعات گیرنده، شیوه‌های انتقال، محدودیت‌ها و هزینه‌های پیشنهادی را برای انتخاب مسیر انتقال می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/ValidateSmartTransfer` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ متعلق به مشتری و مقصد از داده قابل شناسایی شبیه‌ساز باشد. فعال بودن هر راه انتقال را از isActive و پیام همان ردیف بخوانید؛ صرف پاسخ موفق به معنای مجاز بودن همه راه‌ها نیست.

**رفتار و اثر بر وضعیت:** مبدأ، مقصد و مبلغ را بررسی، مسیرهای انتقال و محدودیت/کارمزد هرکدام را محاسبه و برای کارت مرجع استعلام می‌سازد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sourceDepositNumber", "destinationNumber", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sourceDepositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: sourceDepositNumber |
| `$.destinationNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره مقصد (کارت، سپرده یا شبا) | SmartTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: destinationNumber |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 8, 9, 10, 11 |
| `$.data.receiverFirstName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverFirstName |
| `$.data.receiverLastName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام خانوادگی گیرنده | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverLastName |
| `$.data.receiverDepositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverDepositNumber |
| `$.data.destinationCardInfo` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: destinationCardInfo |
| `$.data.receiverIbanNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverIbanNumber |
| `$.data.receiverCardNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverCardNumber |
| `$.data.mySelf` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: mySelf |
| `$.data.depositWithdrawableAmount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: depositWithdrawableAmount |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | طبق جدول-فهرست اقالم ValidateSmartTransferItem | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | طبق جدول-فهرست اقالم ValidateSmartTransferItem | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: items |
| `$.data.items[].transferTime` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: transferTime |
| `$.data.items[].minTransfer` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: minTransfer |
| `$.data.items[].wage` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | کارمزد | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: wage |
| `$.data.items[].maxTransfer` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: maxTransfer |
| `$.data.items[].isActive` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | آیا رکورد/خدمت فعال است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: isActive |
| `$.data.items[].transferLimitToday` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: transferLimitToday |
| `$.data.items[].errorMessage` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: errorMessage |
| `$.data.items[].transferTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | transfer عنوان متنی | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: transferTitle |
| `$.data.items[].referenceNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره مرجع | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: referenceNumber |
| `$.data.items[].receiverFirstName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverFirstName |
| `$.data.items[].receiverLastName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام خانوادگی گیرنده | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: receiverLastName |
| `$.data.items[].destinationCardInfo` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: destinationCardInfo |
| `$.data.items[].transferType` | `anyOf[1]` | `integer enum [1, 2, 3, 4, 6, 7]` | بله | خیر | enum=[1,2,3,4,6,7] | EnumTransferTransactionType : 1,2,3,4,6,7 | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: transferType |
| `$.data.items[].hasReason` | `anyOf[1]` | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: hasReason |
| `$.data.destinationInfoSaved` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: destinationInfoSaved |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 8، 9، 10، 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `validate_smart_transfer`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_transfer_limits"></a>

### API 024 — دریافت سقف‌های انتقال

شناسه قرارداد: `get_transfer_limits`

حداقل، حداکثر و اطلاعات سقف‌های انتقال را برای نمایش یا اعتبارسنجی اولیه دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/TransactionLimit` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ متعلق به مشتری باشد. حداقل/حداکثر و مانده سقف روز/ماه تابع پروفایل فعال و تراکنش‌های قبلی است.

**رفتار و اثر بر وضعیت:** حداقل، حداکثر و مانده سقف روزانه/ماهانه مسیرهای انتقال را براساس پروفایل تنظیم‌شده محاسبه می‌کند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sourceDepositNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sourceDepositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 31؛ جدول 2؛ نام جدول: sourceDepositNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 31, 32, 33 |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | TransactionLimitItem طبق جدول-فهرست اقالم | SmartTransfer.pdf؛ صفحه 32؛ جدول 1؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | TransactionLimitItem طبق جدول-فهرست اقالم | SmartTransfer.pdf؛ صفحه 32؛ جدول 1؛ نام جدول: items |
| `$.data.items[].transferTime` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: transferTime |
| `$.data.items[].minTransfer` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: minTransfer |
| `$.data.items[].maxTransfer` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: maxTransfer |
| `$.data.items[].transferLimitToday` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: transferLimitToday |
| `$.data.items[].transferLimitMonthly` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: transferLimitMonthly |
| `$.data.items[].transferLimitMonthlyToOwn` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: transferLimitMonthlyToOwn |
| `$.data.items[].transferType` | `anyOf[1]` | `integer enum [1, 2, 3, 4, 6, 7]` | بله | خیر | enum=[1,2,3,4,6,7] | EnumTransferTransactionType : 1,2,3,4,6,7 | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: transferType |
| `$.data.items[].transferTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | transfer عنوان متنی | SmartTransfer.pdf؛ صفحه 32؛ جدول 2؛ نام جدول: transferTitle |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 31، 32، 33
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_transfer_limits`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-transfer_to_own"></a>

### API 025 — انتقال بین حساب‌های خود

شناسه قرارداد: `transfer_to_own`

وجه را بین سپرده‌های متعلق به همان مشتری طبق مشخصات مبدأ، مقصد، مبلغ و شرح انتقال جابه‌جا می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/TransferToOwn` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** هر دو حساب متعلق به یک مشتری باشند؛ مانده و سقف جاری کفایت کند. این API کلید idempotency در بدنه ندارد؛ تکرار عادی درخواست ممکن است پرداخت مستقل دیگری ایجاد کند.

**رفتار و اثر بر وضعیت:** مالکیت هر دو سپرده را بررسی و انتقال اتمیک بین سپرده‌های همان مشتری را با رسید ثبت می‌کند؛ خود endpoint فاقد کلید idempotency مستند است.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sourceAccount", "sourceComment", "destinationAccount", "destinationComment", "reasonCode", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sourceAccount` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حساب مبدا | SmartTransfer.pdf؛ صفحه 29؛ جدول 2؛ نام جدول: sourceAccount |
| `$.sourceComment` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شرح مبدا | SmartTransfer.pdf؛ صفحه 29؛ جدول 2؛ نام جدول: sourceComment |
| `$.destinationAccount` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حساب مقصد | SmartTransfer.pdf؛ صفحه 29؛ جدول 2؛ نام جدول: destinationAccount |
| `$.destinationComment` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شرح مقصد | SmartTransfer.pdf؛ صفحه 29؛ جدول 2؛ نام جدول: destinationComment |
| `$.reasonCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دلیل | SmartTransfer.pdf؛ صفحه 29؛ جدول 2؛ نام جدول: reasonCode |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 29؛ جدول 2؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 29, 30 |
| `$.data.transactionId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی تراکنش | SmartTransfer.pdf؛ صفحه 30؛ جدول 2؛ نام جدول: transactionId |
| `$.data.refranceNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره مرجع با املای عین قرارداد. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 30؛ جدول 2؛ نام جدول: refranceNumber |
| `$.data.destinationIban` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شبای مقصد | SmartTransfer.pdf؛ صفحه 30؛ جدول 2؛ نام جدول: destinationIban |
| `$.data.sourceIban` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شبای مبدا | SmartTransfer.pdf؛ صفحه 30؛ جدول 2؛ نام جدول: sourceIban |
| `$.data.transactionTransferId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی انتقال | SmartTransfer.pdf؛ صفحه 30؛ جدول 2؛ نام جدول: transactionTransferId |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 29، 30
- قرارداد اجرایی: `contracts/operations.json`، ردیف `transfer_to_own`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-transfer_to_other_step1"></a>

### API 026 — انتقال داخلی به دیگران؛ مرحله استعلام

شناسه قرارداد: `transfer_to_other_step1`

مرحله استعلام انتقال داخلی به سپرده شخص دیگر؛ مبدأ، مقصد، مبلغ و شرح‌ها را می‌گیرد و زمینه ادامه انتقال را آماده می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/TransferToOtherStep1` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مبدأ متعلق به مشتری و مقصد متعلق به مشتری دیگری باشد؛ مانده و حدود انتقال بررسی می‌شوند. فقط مدل سپرده/مبلغ این مسیر مشترک را بفرستید.

**رفتار و اثر بر وضعیت:** انتقال داخلی را پیش‌اعتبارسنجی و درخواست پنج‌دقیقه‌ای با شناسه transactionTransferId ایجاد می‌کند؛ هنوز پول جابه‌جا نمی‌شود.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["destinationDescription", "destinationDepositNumber", "sourceDescription", "sourceDepositNumber", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.destinationDescription` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شرح مقصد | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: destinationDescription |
| `$.destinationDepositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مقصد | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: destinationDepositNumber |
| `$.sourceDescription` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شرح مبدا | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: sourceDescription |
| `$.sourceDepositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: sourceDepositNumber |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 11, 12, 13 |
| `$.data.destinationDescription` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح مقصد | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: destinationDescription |
| `$.data.destinationDepositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مقصد | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: destinationDepositNumber |
| `$.data.sourceDescription` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح مبدا | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: sourceDescription |
| `$.data.sourceDepositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: sourceDepositNumber |
| `$.data.senderFullName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 12؛ جدول 3؛ نام جدول: senderFullName |
| `$.data.recieverName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام گیرنده | SmartTransfer.pdf؛ صفحه 12؛ جدول 3؛ نام جدول: recieverName |
| `$.data.recieverLastName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 12؛ جدول 3؛ نام جدول: recieverLastName |
| `$.data.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 11؛ جدول 2؛ نام جدول: amount |
| `$.data.transactionTransferId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی انتقال | SmartTransfer.pdf؛ صفحه 12؛ جدول 3؛ نام جدول: transactionTransferId |

#### نکته قرارداد و حدود این شبیه‌سازی

- صفحات ۵ تا ۷ و ۱۱ تا ۱۳ انتقال هوشمند، دو قرارداد متفاوت را به POST /Bank/v2/Transfer/TransferToOtherStep1 نسبت داده‌اند. در فهرست عملیات دو ردیف ولی از نظر مسیر یک endpoint است.

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 11، 12، 13
- قرارداد اجرایی: `contracts/operations.json`، ردیف `transfer_to_other_step1`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-transfer_to_other_step2"></a>

### API 027 — انتقال داخلی به دیگران؛ مرحله تأیید

شناسه قرارداد: `transfer_to_other_step2`

مرحله تأیید میانی انتقال داخلی را با مرجع مرحله قبل انجام می‌دهد تا انتقال برای اعمال نهایی آماده شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/TransferToOtherStep2` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** transactionTransferId از مرحله اول همین نشست و هنوز معتبر باشد. tracker خروجی را برای مرحله سوم نگه دارید.

**رفتار و اثر بر وضعیت:** پیش‌درخواست داخلی همان نشست را تأیید می‌کند و tracker و رمز یکبارمصرف می‌سازد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["transactionTransferId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.transactionTransferId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی انتقال | SmartTransfer.pdf؛ صفحه 14؛ جدول 1؛ نام جدول: transactionTransferId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 13, 14, 15 |
| `$.data.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 14؛ جدول 5؛ نام جدول: tracker |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 13، 14، 15
- قرارداد اجرایی: `contracts/operations.json`، ردیف `transfer_to_other_step2`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-transfer_to_other_step3"></a>

### API 028 — انتقال داخلی به دیگران؛ اعمال با رمز

شناسه قرارداد: `transfer_to_other_step3`

انتقال داخلی را در مرحله نهایی با رمز و مرجع مربوط تکمیل می‌کند و نتیجه را برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/TransferToOtherStep3` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** tracker تأییدشده مرحله دوم و OTP متعلق به آن لازم است؛ مرحله نهایی مانده و حدود را دوباره کنترل می‌کند.

**رفتار و اثر بر وضعیت:** tracker و رمز یکبارمصرف را بررسی و انتقال داخلی را اتمیک ثبت می‌کند؛ درخواست نهایی تکراری با همان ورودی رسید قبلی می‌دهد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["tracker", "otp", "reasonCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: tracker |
| `$.otp` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یکبار مصرف | SmartTransfer.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: otp |
| `$.reasonCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دلیل | SmartTransfer.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: reasonCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 15, 16 |
| `$.data.transactionTransferId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی انتقال | SmartTransfer.pdf؛ صفحه 16؛ جدول 2؛ نام جدول: transactionTransferId |
| `$.data.transactionId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی تراکنش | SmartTransfer.pdf؛ صفحه 16؛ جدول 2؛ نام جدول: transactionId |
| `$.data.transactionCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 16؛ جدول 2؛ نام جدول: transactionCode |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 15، 16
- قرارداد اجرایی: `contracts/operations.json`، ردیف `transfer_to_other_step3`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-satna"></a>

### API 029 — ثبت انتقال ساتنا

شناسه قرارداد: `satna`

درخواست انتقال ساتنا را با مشخصات مبدأ، شبای مقصد و مبلغ ثبت می‌کند؛ تأیید نهایی در ApproveSatna انجام می‌شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/Satna` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ متعلق به مشتری و مقصد برای راه ساتنا در داده مصنوعی مجاز باشد؛ مبلغ و سقف پروفایل جاری کنترل می‌شوند.

**رفتار و اثر بر وضعیت:** محدودیت‌های پروفایل محلی ساتنا را بررسی و پیش‌درخواست/رمز یکبارمصرف می‌سازد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["destinationDepNum", "recieverName", "recieverlastName", "sourceDepNum", "description", "detailType", "transactionBillNumber", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.destinationDepNum` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شبای مقصد/شماره سپرده | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: destinationDepNum |
| `$.recieverName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام گیرنده | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: recieverName |
| `$.recieverlastName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام خانوادگی گیرنده | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: recieverlastName |
| `$.sourceDepNum` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: sourceDepNum |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: description |
| `$.detailType` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع جزئیات | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: detailType |
| `$.transactionBillNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی پرداخت | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: transactionBillNumber |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 17, 18 |
| `$.data.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 18؛ جدول 2؛ نام جدول: tracker |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 17، 18
- قرارداد اجرایی: `contracts/operations.json`، ردیف `satna`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-approve_satna"></a>

### API 030 — تأیید انتقال ساتنا

شناسه قرارداد: `approve_satna`

درخواست ساتنای ثبت‌شده را با اطلاعات تأیید لازم نهایی می‌کند. ثبت یا تأیید درخواست را نباید بدون قرارداد تسویه معادل وصول واقعی دانست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/ApproveSatna` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** tracker و OTP از ثبت ساتنا همین نشست باشند. تغییر مبلغ/مقصد با tracker مرحله قبل مجاز نیست.

**رفتار و اثر بر وضعیت:** پیش‌درخواست ساتنا را با رمز تأیید نهایی و برداشت/واریز محلی ثبت می‌کند؛ شبکه ساتنا و تسویه واقعی اجرا نمی‌شوند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["tracker", "otp", "reasonCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 19؛ جدول 2؛ نام جدول: tracker |
| `$.otp` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یکبار مصرف | SmartTransfer.pdf؛ صفحه 19؛ جدول 2؛ نام جدول: otp |
| `$.reasonCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دلیل | SmartTransfer.pdf؛ صفحه 19؛ جدول 2؛ نام جدول: reasonCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 19, 20 |
| `$.data.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی تراکنش | SmartTransfer.pdf؛ صفحه 20؛ جدول 1؛ نام جدول: transactionId |
| `$.data.inquiry` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | نیاز به استعالم وضعیت | SmartTransfer.pdf؛ صفحه 20؛ جدول 1؛ نام جدول: inquiry |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 19، 20
- قرارداد اجرایی: `contracts/operations.json`، ردیف `approve_satna`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-paya"></a>

### API 031 — ثبت انتقال پایا

شناسه قرارداد: `paya`

درخواست انتقال پایا را ثبت می‌کند و زمینه تأیید مرحله بعد را ایجاد می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/Paya` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ متعلق به مشتری و مقصد برای راه پایا در داده مصنوعی مجاز باشد؛ مبلغ و سقف پروفایل جاری کنترل می‌شوند.

**رفتار و اثر بر وضعیت:** محدودیت‌های پروفایل محلی پایا را بررسی و پیش‌درخواست/رمز یکبارمصرف می‌سازد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["destinationDepNum", "recieverName", "recieverlastName", "sourceDepNum", "description", "detailType", "transactionBillNumber", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.destinationDepNum` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شبای مقصد/شماره سپرده | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: destinationDepNum |
| `$.recieverName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام گیرنده | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: recieverName |
| `$.recieverlastName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام خانوادگی گیرنده | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: recieverlastName |
| `$.sourceDepNum` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: sourceDepNum |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: description |
| `$.detailType` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع جزئیات | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: detailType |
| `$.transactionBillNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی پرداخت | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: transactionBillNumber |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 21؛ جدول 1؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 20, 21, 22 |
| `$.data.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 22؛ جدول 2؛ نام جدول: tracker |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 20، 21، 22
- قرارداد اجرایی: `contracts/operations.json`، ردیف `paya`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-approve_paya"></a>

### API 032 — تأیید انتقال پایا

شناسه قرارداد: `approve_paya`

درخواست پایای قبلی را با اطلاعات تأیید نهایی می‌کند؛ زمان و چرخه تسویه واقعی در این APIها به‌تنهایی تضمین نمی‌شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/ApprovePaya` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** tracker و OTP از ثبت پایا همین نشست باشند. این تأیید دفتر محلی را تغییر می‌دهد و به معنی تسویه در چرخه واقعی پایا نیست.

**رفتار و اثر بر وضعیت:** پیش‌درخواست پایا را با رمز تأیید نهایی و انتقال محلی ثبت می‌کند؛ چرخه تسویه بیرونی وجود ندارد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["tracker", "otp", "reasonCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 23؛ جدول 2؛ نام جدول: tracker |
| `$.otp` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یکبار مصرف | SmartTransfer.pdf؛ صفحه 23؛ جدول 2؛ نام جدول: otp |
| `$.reasonCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دلیل | SmartTransfer.pdf؛ صفحه 23؛ جدول 2؛ نام جدول: reasonCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 23, 24 |
| `$.data.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی تراکنش | SmartTransfer.pdf؛ صفحه 24؛ جدول 1؛ نام جدول: transactionId |
| `$.data.inquiry` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | نیاز به استعالم وضعیت | SmartTransfer.pdf؛ صفحه 24؛ جدول 1؛ نام جدول: inquiry |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 23، 24
- قرارداد اجرایی: `contracts/operations.json`، ردیف `approve_paya`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-pol"></a>

### API 033 — ثبت انتقال پل

شناسه قرارداد: `pol`

درخواست انتقال پل را برای مبدأ، مقصد و مبلغ موردنظر ثبت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/Pol` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مبدأ و مقصد مجاز، مبلغ در محدوده و تعداد ورودی روزانه پل زیر سقف پروفایل آزمایشی باشند.

**رفتار و اثر بر وضعیت:** محدودیت مبلغ و تعداد ورودی پل در پروفایل آزمایشی را بررسی و پیش‌درخواست/رمز یکبارمصرف می‌سازد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["destinationDepNum", "receiverName", "receiverLastName", "sourceDepNum", "description", "detailType", "transactionBillNumber", "amount"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.destinationDepNum` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شبای مقصد/شماره سپرده | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: destinationDepNum |
| `$.receiverName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام گیرنده | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: receiverName |
| `$.receiverLastName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام خانوادگی گیرنده | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: receiverLastName |
| `$.sourceDepNum` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: sourceDepNum |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: description |
| `$.detailType` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع جزئیات | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: detailType |
| `$.transactionBillNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی پرداخت | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: transactionBillNumber |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 25؛ جدول 2؛ نام جدول: amount |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 25, 26 |
| `$.data.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 26؛ جدول 2؛ نام جدول: tracker |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 25، 26
- قرارداد اجرایی: `contracts/operations.json`، ردیف `pol`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-approve_pol"></a>

### API 034 — تأیید انتقال پل

شناسه قرارداد: `approve_pol`

مرحله تأیید درخواست پل را اجرا می‌کند و نتیجه انتقال را برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Transfer/ApprovePol` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** tracker و OTP از ثبت پل همین نشست باشند؛ در زمان تأیید مانده، سقف و محدودیت مقصد دوباره بررسی می‌شوند.

**رفتار و اثر بر وضعیت:** پس از بررسی tracker، رمز و محدودیت‌های جاری، انتقال پل را در دفتر محلی ثبت می‌کند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["tracker", "otp", "reasonCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 27؛ جدول 2؛ نام جدول: tracker |
| `$.otp` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یکبار مصرف | SmartTransfer.pdf؛ صفحه 27؛ جدول 2؛ نام جدول: otp |
| `$.reasonCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دلیل | SmartTransfer.pdf؛ صفحه 27؛ جدول 2؛ نام جدول: reasonCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 27, 28 |
| `$.data.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی تراکنش | SmartTransfer.pdf؛ صفحه 28؛ جدول 1؛ نام جدول: transactionId |
| `$.data.inquiry` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | نیاز به استعالم وضعیت | SmartTransfer.pdf؛ صفحه 28؛ جدول 1؛ نام جدول: inquiry |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 27، 28
- قرارداد اجرایی: `contracts/operations.json`، ردیف `approve_pol`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-send_smart_harim_otp"></a>

### API 035 — ارسال رمز پویای کارت در انتقال هوشمند

شناسه قرارداد: `send_smart_harim_otp`

رمز پویای کارت را در جریان انتقال هوشمند از مسیر CardTransfer درخواست می‌کند؛ با مسیر مشابه Card متفاوت است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/CardTransfer/SendHarimOtp` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** pan و destinationPan با مبلغ مثبت در زمینه همان انتقال کارت باشند؛ otpActionType=46 سیاست اجرای مشترک کارت‌به‌کارت است، با وجود مقدار 0 در مثال SmartTransfer.

**رفتار و اثر بر وضعیت:** همان منطق رمز کارت‌به‌کارت را برای مسیر SmartTransfer اجرا می‌کند و مقدار 46 را لازم می‌داند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["pan", "destinationPan", "cardAcceptorName", "amount", "otpActionType"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.pan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت | SmartTransfer.pdf؛ صفحه 38؛ جدول 3؛ نام جدول: pan |
| `$.destinationPan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مقصد | SmartTransfer.pdf؛ صفحه 38؛ جدول 3؛ نام جدول: destinationPan |
| `$.cardAcceptorName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام پذیرنده | SmartTransfer.pdf؛ صفحه 38؛ جدول 3؛ نام جدول: cardAcceptorName |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 38؛ جدول 1؛ نام جدول: amount |
| `$.otpActionType` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع عملیات رمز پویا | SmartTransfer.pdf؛ صفحه 38؛ جدول 3؛ نام جدول: otpActionType |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 38, 39 |

#### نکته قرارداد و حدود این شبیه‌سازی

- نمونه انتقال هوشمند otpActionType=0 دارد، اما سند کارت‌به‌کارت برای همین عملیات ۴۶ را ذکر می‌کند. شبیه‌ساز برای OTP کارت‌به‌کارت مقدار ۴۶ را اجرا می‌کند.
- ساختار data پاسخ OTP انتقال هوشمند در سند تعیین نشده است؛ null خروجی محلی شبیه‌ساز است.
- مثال مستند 0 دارد ولی شبیه‌ساز برای کارت‌به‌کارت فقط 46 می‌پذیرد؛ نیازمند تأیید بانک.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 38، 39
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_smart_harim_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-smart_card_transfer"></a>

### API 036 — کارت به کارت هوشمند

شناسه قرارداد: `smart_card_transfer`

مرحله کارت‌به‌کارت در جریان انتقال هوشمند را با قرارداد مستقل مسیر CardTransfer اجرا می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/CardTransfer/CardTransfer` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مرجع استعلام، transactionToken، OTP، کارت مبدأ و مقصد و مبلغ باید با هم تطبیق داشته باشند؛ نام فیلدهای این مسیر با CardTransfer معمولی متفاوت است.

**رفتار و اثر بر وضعیت:** همان منطق کارت‌به‌کارت اتمیک را با نام فیلدهای مسیر SmartTransfer اجرا می‌کند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sourceCardNumber", "destinationCardNumber", "pin", "cvv2", "expireMonth", "expireYear", "transactionToken", "destinationCardName", "referenceNumber", "description", "amount", "serviceId", "serviceCategoryId", "saveDestinationCard"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sourceCardNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مبدا | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: sourceCardNumber |
| `$.destinationCardNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت مقصد | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: destinationCardNumber |
| `$.pin` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز دوم کارت | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: pin |
| `$.cvv2` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | CVV2 | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: cvv2 |
| `$.expireMonth` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ماه انقضا | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: expireMonth |
| `$.expireYear` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سال انقضا | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: expireYear |
| `$.transactionToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن تراکنش | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: transactionToken |
| `$.destinationCardName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام دلخواه کارت مقصد | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: destinationCardName |
| `$.referenceNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره مرجع | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: referenceNumber |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: description |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: amount |
| `$.serviceId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی سرویس | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: serviceId |
| `$.serviceCategoryId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی دسته‌ی سرویس | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: serviceCategoryId |
| `$.saveDestinationCard` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | ذخیره‌ی کارت مقصد | SmartTransfer.pdf؛ صفحه 40؛ جدول 2؛ نام جدول: saveDestinationCard |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 40, 41, 42 |
| `$.data.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی تراکنش | SmartTransfer.pdf؛ صفحه 41؛ جدول 3؛ نام جدول: transactionId |
| `$.data.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | SmartTransfer.pdf؛ صفحه 41؛ جدول 3؛ نام جدول: tracker |

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 40، 41، 42
- قرارداد اجرایی: `contracts/operations.json`، ردیف `smart_card_transfer`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `card_transfer`.

---

<a id="op-get_transfer_transaction"></a>

### API 037 — جزئیات انتقال با شناسه؛ مسیر مستند TransactionLimit

شناسه قرارداد: `get_transfer_transaction`

با id، جزئیات یک انتقال را بازیابی می‌کند؛ با وجود نام TransactionLimit در URL، محتوای مستند مربوط به جزئیات انتقال است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Transaction/v2/Transfer/TransactionLimit` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `1`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** id همان شناسه انتقال دسترس‌پذیر مشتری باشد. این عملیات جزئیات انتقال است؛ نام TransactionLimit در URL به معنی استعلام سقف نیست.

**رفتار و اثر بر وضعیت:** جزئیات انتقال متعلق به مشتری را با شناسه انتقال می‌خواند؛ نام مسیر TransactionLimit باوجود محتوای جزئیات حفظ شده است.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["id"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.id` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه رکورد در همین خدمت؛ با شناسه خدمات دیگر یکسان فرض نشود. نام در جدول سند: Id؛ نام مصرفی این schema: id. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 33؛ جدول 3؛ نام جدول: id |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.id` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه رکورد در همین خدمت؛ با شناسه خدمات دیگر یکسان فرض نشود. نام در جدول سند: Id؛ نام مصرفی این schema: id. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 33؛ جدول 3؛ نام جدول: id |
| `$.data.userId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: UserId؛ نام مصرفی این schema: userId. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: UserId |
| `$.data.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ عملیات؛ در شبیه‌ساز مبالغ پولی به ریال و در عمل به‌صورت عدد صحیح پردازش می‌شوند. نام در جدول سند: Amount؛ نام مصرفی این schema: amount. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: Amount |
| `$.data.timeStamp` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: TimeStamp؛ نام مصرفی این schema: timeStamp. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: TimeStamp |
| `$.data.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه پیگیری عملیات. نام در جدول سند: Tracker؛ نام مصرفی این schema: tracker. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: Tracker |
| `$.data.destinationIban` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شبای مقصد. نام در جدول سند: DestinationIban؛ نام مصرفی این schema: destinationIban. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: DestinationIban |
| `$.data.destinationDescription` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شرح عملیات در سمت حساب مقصد. نام در جدول سند: DestinationDescription؛ نام مصرفی این schema: destinationDescription. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: DestinationDescription |
| `$.data.recieverName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: RecieverName؛ نام مصرفی این schema: recieverName. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: RecieverName |
| `$.data.recieverLastName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: RecieverLastName؛ نام مصرفی این schema: recieverLastName. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 34؛ جدول 2؛ نام جدول: RecieverLastName |
| `$.data.createDateTime` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.date` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: Date؛ نام مصرفی این schema: date. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: Date |
| `$.data.sourceIban` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: SourceIban؛ نام مصرفی این schema: sourceIban. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: SourceIban |
| `$.data.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیح مرتبط با عملیات یا فیلتر توضیحات، مطابق کاربرد سرویس. نام در جدول سند: Description؛ نام مصرفی این schema: description. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: Description |
| `$.data.transactionId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه تراکنش ثبت‌شده. نام در جدول سند: TransactionId؛ نام مصرفی این schema: transactionId. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: TransactionId |
| `$.data.detailType` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: DetailType؛ نام مصرفی این schema: detailType. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: DetailType |
| `$.data.transactionBillNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: TransactionBillNumber؛ نام مصرفی این schema: transactionBillNumber. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: TransactionBillNumber |
| `$.data.commissionDepositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. نام در جدول سند: CommissionDepositNumber؛ نام مصرفی این schema: commissionDepositNumber. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: CommissionDepositNumber |
| `$.data.refranceNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره مرجع با املای عین قرارداد. نام در جدول سند: RefranceNumber؛ نام مصرفی این schema: refranceNumber. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحه 35؛ جدول 1؛ نام جدول: RefranceNumber |
| `$.data.status` | اصلی | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | وضعیت در دامنه همین خدمت؛ مقادیر مجاز به قرارداد محلی/سند وابسته است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.type` | اصلی | `integer enum [1, 2, 3, 4, 6, 7]` | بله | خیر | enum=[1,2,3,4,6,7] | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.payId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه پرداخت/فیلتر شناسه پرداخت. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.sourceComment` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح انتقال در سمت حساب مبدأ. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.destinationComment` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح انتقال در سمت حساب مقصد. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |
| `$.data.uncertain` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | SmartTransfer.pdf؛ صفحات 33, 34, 35, 36 |

#### نکته قرارداد و حدود این شبیه‌سازی

- مسیر Transaction/v2/Transfer/TransactionLimit نامی شبیه سقف انتقال دارد ولی ورودی id و خروجی آن جزئیات انتقال است؛ مسیر سند عیناً حفظ شده است.
- فیلد uncertain فقط در نمونه پاسخ دیده می‌شود و در جدول توضیح ندارد.
- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S16](#source-s16) `SmartTransfer.pdf`، صفحات فیزیکی 33، 34، 35، 36
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_transfer_transaction`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `dispatch`.

---

<a id="op-get_mobile_transfer"></a>

### API 038 — دریافت وضعیت انتقال با شماره موبایل

شناسه قرارداد: `get_mobile_transfer`

وضعیت و سپرده متصل به انتقال با شماره موبایل را برمی‌گرداند؛ در صورت نبود تنظیم، مفهوم پاسخ خالی در سند مبهم است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/MobileTransfer/Get` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** mobileNumber متعلق به مالک توکن باشد. نبود تنظیمات به معنی نبود انتقال موبایلی است، نه نبود حساب بانکی.

**رفتار و اثر بر وضعیت:** اتصال شماره همراه مالک توکن به سپرده منتخب را می‌خواند؛ اگر اتصال تعریف نشده باشد null می‌دهد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["mobileNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.mobileNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | MobileTransfer.docx؛ جدول 6؛ نام جدول: mobileNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | anyOf[1].additionalProperties=false؛ anyOf[2].additionalProperties=false | خروجی سرویس (طبق جدول GetMobileTransferResponse) | MobileTransfer.docx؛ جدول 7؛ نام جدول: data |
| `$.data.depostInfo` | `anyOf[1]` | `object` | بله | خیر | additionalProperties=false | طبق جدول DepositAndCardItem | MobileTransfer.docx؛ جدول 8؛ نام جدول: depostInfo |
| `$.data.depostInfo.depositNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | MobileTransfer.docx؛ جدول 8؛ نام جدول: depositNumber |
| `$.data.depostInfo.mainCustomerNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: mainCustomerNumber |
| `$.data.depostInfo.depositTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان سپرده | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositTitle |
| `$.data.depostInfo.depositTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی depositType | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositTypeTitle |
| `$.data.depostInfo.depositTypeNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositTypeNumber |
| `$.data.depostInfo.depositState` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositState |
| `$.data.depostInfo.depositIban` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره شبای سپرده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositIban |
| `$.data.depostInfo.currency` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | ارز | MobileTransfer.docx؛ جدول 9؛ نام جدول: currency |
| `$.data.depostInfo.fullName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام و نام خانوادگی | MobileTransfer.docx؛ جدول 9؛ نام جدول: fullName |
| `$.data.depostInfo.openingDate` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: openingDate |
| `$.data.depostInfo.openingDateSecond` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: openingDateSecond |
| `$.data.depostInfo.cardNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره کارت | MobileTransfer.docx؛ جدول 9؛ نام جدول: cardNumber |
| `$.data.depostInfo.cardExpireYear` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: cardExpireYear |
| `$.data.depostInfo.cardExpireMonth` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: cardExpireMonth |
| `$.data.depostInfo.cardTypeResponse` | `anyOf[1]` | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | Enum CardTypeResponse: 0,1,2,3,4,5 | MobileTransfer.docx؛ جدول 9؛ نام جدول: cardTypeResponse |
| `$.data.depostInfo.openingDateMiladi` | `anyOf[1]` | `string` | بله | خیر | format="date-time" | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: openingDateMiladi |
| `$.data.depostInfo.isLongTerm` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: isLongTerm |
| `$.data.depostInfo.balance` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مانده | MobileTransfer.docx؛ جدول 9؛ نام جدول: balance |
| `$.data.depostInfo.availableBalance` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مانده‌ی قابل برداشت | MobileTransfer.docx؛ جدول 9؛ نام جدول: availableBalance |
| `$.data.depostInfo.isOmidBank` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | متعلق به بانک امید | MobileTransfer.docx؛ جدول 9؛ نام جدول: isOmidBank |
| `$.data.depostInfo.isDefault` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | پیش‌فرض بودن | MobileTransfer.docx؛ جدول 9؛ نام جدول: isDefault |
| `$.data.depostInfo.isChequeReceivableAccount` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: isChequeReceivableAccount |
| `$.data.depostInfo.mobileTransfer` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | MobileTransfer.docx؛ جدول 9؛ نام جدول: mobileTransfer |
| `$.data.depostInfo.depositStatus` | `anyOf[1]` | `integer enum [0, 1, 2, 3, 4, 5, 6, 7]` | بله | خیر | enum=[0,1,2,3,4,5,6,7] | وضعیت سپرده - Enum DepositStatusWS: 0,1,2,3,4,5,6,7 | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositStatus |
| `$.data.depostInfo.depositStatusPersian` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح فارسی depositStatus | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositStatusPersian |
| `$.data.depostInfo.cardStatus` | `anyOf[1]` | `integer enum [0, 1, 2, 3, 4, 5, 6, 7, 8]` | بله | خیر | enum=[0,1,2,3,4,5,6,7,8] | وضعیت کارت - Enum CardStatus: 0,1,2,3,4,5,6,7,8 | MobileTransfer.docx؛ جدول 9؛ نام جدول: cardStatus |
| `$.data.depostInfo.cardStatusPersian` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح فارسی cardStatus | MobileTransfer.docx؛ جدول 9؛ نام جدول: cardStatusPersian |
| `$.data.depostInfo.depositGroup` | `anyOf[1]` | `integer enum [0, 1, 2, 3, 4, 5, 6, 7, 8]` | بله | خیر | enum=[0,1,2,3,4,5,6,7,8] | Enum DepositGroupTypeWS: 0,1,2,3,4,5,6,7,8 | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositGroup |
| `$.data.depostInfo.depositGroupPersian` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شرح فارسی depositGroup | MobileTransfer.docx؛ جدول 9؛ نام جدول: depositGroupPersian |
| `$.data.mobileNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | MobileTransfer.docx؛ جدول 6؛ نام جدول: mobileNumber |
| `$.data.depositNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | MobileTransfer.docx؛ جدول 8؛ نام جدول: depositNumber |
| `$.data.isActive` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | آیا رکورد/خدمت فعال است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | MobileTransfer.docx؛ جدول 8؛ نام جدول: isActive |
| `$.data.description` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | MobileTransfer.docx؛ جدول 8؛ نام جدول: description |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- سند انتقال موبایلی برای نبود تنظیمات پاسخ خالی می‌گوید ولی null یا {} را تفکیک نمی‌کند. فیلد depostInfo با غلط املایی سند حفظ شده است.
- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S15](#source-s15) `MobileTransfer.docx`، بخش `API name: [POST] bank/v2/MobileTransfer/Get`، جدول درخواست 6، جدول پاسخ 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_mobile_transfer`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/mobile_card.py`، تابع `dispatch`.

---

<a id="op-change_mobile_transfer_active_state"></a>

### API 039 — فعال یا غیرفعال کردن انتقال با موبایل

شناسه قرارداد: `change_mobile_transfer_active_state`

قابلیت انتقال با شماره موبایل را برای مشتری فعال یا غیرفعال می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/MobileTransfer/ChangeActiveState` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** depositNumber متعلق به مشتری باشد؛ active وضعیت اتصال موبایل به سپرده را تغییر می‌دهد.

**رفتار و اثر بر وضعیت:** سپرده متعلق به مشتری را به انتقال موبایلی وصل و وضعیت فعال بودن را ذخیره می‌کند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["active", "depositNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.active` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | فعال بودن | MobileTransfer.docx؛ جدول 12؛ نام جدول: active |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | MobileTransfer.docx؛ جدول 12؛ نام جدول: depositNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول MobileTransferChangeActiveStatusResponse) | MobileTransfer.docx؛ جدول 13؛ نام جدول: data |
| `$.data.mobileNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | MobileTransfer.docx؛ جدول 14؛ نام جدول: mobileNumber |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | MobileTransfer.docx؛ جدول 12؛ نام جدول: depositNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S15](#source-s15) `MobileTransfer.docx`، بخش `API name: [POST] bank/v2/MobileTransfer/ChangeActiveState`، جدول درخواست 12، جدول پاسخ 13
- قرارداد اجرایی: `contracts/operations.json`، ردیف `change_mobile_transfer_active_state`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/mobile_card.py`، تابع `dispatch`.

---

<a id="op-change_mobile_transfer_deposit_number"></a>

### API 040 — تغییر سپرده‌ی انتقال با موبایل

شناسه قرارداد: `change_mobile_transfer_deposit_number`

سپرده‌ای را که انتقال با شماره موبایل به آن متصل است تغییر می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/MobileTransfer/ChangeDepositNumber` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** اتصال موبایلی موجود باشد و depositNumber جدید نیز متعلق به مشتری باشد.

**رفتار و اثر بر وضعیت:** سپرده اتصال موبایلی موجود را به سپرده دیگر همان مشتری تغییر می‌دهد.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["depositNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | MobileTransfer.docx؛ جدول 17؛ نام جدول: depositNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) | MobileTransfer.docx؛ جدول 18؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S15](#source-s15) `MobileTransfer.docx`، بخش `API name: [POST] bank/v2/MobileTransfer/ChangeDepositNumber`، جدول درخواست 17، جدول پاسخ 18
- قرارداد اجرایی: `contracts/operations.json`، ردیف `change_mobile_transfer_deposit_number`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/mobile_card.py`، تابع `dispatch`.

---

<a id="op-get_mobile_transfer_agreements"></a>

### API 041 — قوانین و مقررات انتقال با موبایل

شناسه قرارداد: `get_mobile_transfer_agreements`

قوانین و مقررات سرویس انتقال با شماره موبایل را برای نمایش پیش از فعال‌سازی دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/bank/v2/MobileTransfer/Agreements` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فقط Bearer معتبر لازم است؛ متن مقررات مصنوعی است.

**رفتار و اثر بر وضعیت:** متن نمونه مقررات انتقال موبایلی را برمی‌گرداند.

**خطاهای محتمل محلی:** مبدأ غیرمجاز، مقصد ناشناخته یا ناسازگار با راه انتقال، مانده ناکافی، عبور از سقف، مرجع/توکن/OTP نامعتبر، رعایت‌نشدن ترتیب مراحل یا مصرف مرجع با ورودی متفاوت؛ کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | MobileTransfer.docx؛ جدول 20؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S15](#source-s15) `MobileTransfer.docx`، بخش `API name: [GET] bank/v2/MobileTransfer/Agreements`، جدول پاسخ 20
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_mobile_transfer_agreements`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/mobile_card.py`، تابع `dispatch`.

---

<a id="group-loans"></a>

## ۴. تسهیلات، اقساط پرداخت‌شده، مانده و سررسید و پرداخت قسط

### شروع عملی: فهرست تسهیلات، پرداخت‌شده، مانده و سررسید

هر کاربر در دیتابیس تازه چهار تسهیلات دارد. شناسه‌های demo1 برابر `L1001`، `L1003`، `L1004` و `L1005` و شناسه‌های demo2 برابر `L2001`، `L2003`، `L2004` و `L2005` هستند. برای پرداخت یا استعلام از `loanNumber` بازگشتی API استفاده کنید.

| خانواده تسهیلات | مبلغ کل، ریال | تعداد اقساط | وضعیت اولیهٔ نمونه |
|---|---:|---:|---|
| `L1001` / `L2001` | ۹٬۰۰۰٬۰۰۰ | ۳ | هر قسط۳٬۰۰۰٬۰۰۰؛ تاریخ سررسید قراردادی در fixture تعیین نشده |
| `L1003` / `L2003` | ۱۴۴٬۰۰۰٬۰۰۰ | ۲۴ | هر قسط۶٬۰۰۰٬۰۰۰؛ شروع۱۴۰۵/۰۹/۱۵ |
| `L1004` / `L2004` | ۲۱۶٬۰۰۰٬۰۰۰ | ۲۴ | هر قسط۹٬۰۰۰٬۰۰۰؛ شروع۱۴۰۵/۰۸/۱۵؛ قسط اول۴٬۵۰۰٬۰۰۰ پرداخت جزئی دارد |
| `L1005` / `L2005` | ۲۸۸٬۰۰۰٬۰۰۰ | ۲۴ | هر قسط۱۲٬۰۰۰٬۰۰۰؛ شروع۱۴۰۵/۰۷/۱۵؛ قسط اول کامل پرداخت شده |

معانی فیلترها در این شبیه‌ساز:

| API / فیلد | 1 | 2 | 3 |
|---|---|---|---|
| `get_loan_list.loanStateTypes` | همه تسهیلات | تسویه‌شده | تسویه‌نشده |
| `get_installments.installmentType` | همه اقساط | کامل پرداخت‌شده | دارای مانده؛ شامل پرداخت‌نشده و پرداخت جزئی |

فیلتر3 به معنی «فقط معوقه» نیست؛ اقساط آیندهٔ دارای مانده را هم شامل می‌شود. `countOfMaturedUnpaid` و `totalMaturedUnpaidAmount` جمع کل اقساط سررسیدشدهٔ دارای مانده را نشان می‌دهند و با فیلتر/صفحه‌بندی تغییر نمی‌کنند. در قرارداد محلی، سررسید امروز نیز matured محسوب می‌شود؛ برای «معوقهٔ قبل از امروز» باید تاریخ قسط کمتر از تاریخ امروز تهران باشد.

```python
from client.bank_client import BankClient

with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    loans = bank.call("get_loan_list", {
        "pageNumber": 0, "pageSize": 50, "loanStateTypes": 1
    })["data"]
    all_rows = bank.call("get_installments", {
        "loanNumber": "L1004", "pageNumber": 0, "pageSize": 50, "installmentType": 1
    })["data"]
    paid_rows = bank.call("get_installments", {
        "loanNumber": "L1005", "pageNumber": 0, "pageSize": 50, "installmentType": 2
    })["data"]
    outstanding_rows = bank.call("get_installments", {
        "loanNumber": "L1004", "pageNumber": 0, "pageSize": 50, "installmentType": 3
    })["data"]
    print(loans, all_rows, paid_rows, outstanding_rows)
```

در ردیف‌های محلی، `payStatus=0` بدون پرداخت،1 پرداخت کامل و2 پرداخت جزئی است. سند عدد3 را نیز در enum ذکر کرده ولی معنای آن را تعریف نکرده و fixture این بسته آن را تولید نمی‌کند. برای محاسبهٔ وضعیت، مبالغ `payedAmount` و `unpaidAmount` را هم بررسی کنید. `delayDay` و جریمه در fixture قاعدهٔ محاسبهٔ قطعی بانک ندارند؛ صفر بودن `delayDay` به معنی نداشتن قسط معوق نیست.

در تاریخ نمونهٔ ۱۴۰۵/۰۹/۱۵، اگر هنوز پرداخت تازه‌ای انجام نشده باشد، شمار/ماندهٔ matured برای `L1003` برابر1/6000000، برای `L1004` برابر2/13500000 و برای `L1005` برابر2/24000000 است. مقدارها تابع تاریخ واقعی تهران و پرداخت‌های ثبت‌شده‌اند؛ مقدار ثابت همهٔ روزها نیستند. برای `L1001` و `L2001` تا وقتی مانده دارند، دو جمع سررسید `null` است چون زمان سررسید معلوم نیست. پس از تسویهٔ کامل، جمع و تعداد صفر می‌شود.

### تاریخ و انتخاب قسط معین

API مستند `GetInstallments` در مدل `loanRows` تاریخ سررسید و شناسهٔ مستقل قسط ندارد. این بسته آن فیلدها را به schema بانک اضافه نکرده است. برای دیدن برنامهٔ موجودِ تسهیلات۲۴ماهه، افزونهٔ محلی رمز‌شدهٔ `/__simulator/v1/installments/schedule` را استفاده کنید:

```python
import secrets

with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    schedule = bank.extension("/__simulator/v1/installments/schedule", {
        "loan_number": "L1004", "request_nonce": secrets.token_hex(24)
    })
    print(schedule["items"])
```

این پاسخ، قرارداد اختصاصی شبیه‌ساز است و پوستهٔ بانکی `data/isSuccess` ندارد. برای انتخاب قسط معین، محافظ پرداخت و جلوگیری از پرداخت تکراری، بخش افزونه‌های محلی انتهای راهنما را بخوانید.

### پرداخت قسط با API مستند

```python
with BankClient("http://192.168.250.199:7060") as bank:
    bank.login_demo("demo1")
    receipt = bank.call("pay_installment", {
        "additionalDescription": "پرداخت آزمایشی قسط",
        "loanNumber": "L1004", "depositNumber": "0900000001001",
        "amount": 100000, "isOtherInstallment": False, "saveLoanNumber": False
    })["data"]
    print(receipt)
    updated = bank.call("get_installments", {
        "loanNumber": "L1004", "pageNumber": 0, "pageSize": 50, "installmentType": 1
    })["data"]
    print(updated)
```

این درخواست100000 ریال از حساب برداشت و ماندهٔ تسهیلات را همین مقدار کم می‌کند. بدون محافظ محلی، پرداخت از اولین ردیف دارای مانده در ترتیب ذخیره‌شده تخصیص پیدا می‌کند و در صورت کافی‌بودن مبلغ، روی ردیف‌های بعد ادامه می‌یابد. بدنهٔ API مستند فیلد `installmentId` ندارد؛ چنین فیلدی اضافه نکنید. پرداخت بیشتر از کل مانده یا بدون موجودی کافی رد می‌شود و تغییر ناقص مانده ثبت نمی‌شود.

برای پرداخت تسهیلات کاربر دیگر، حساب پرداخت‌کننده باید متعلق به کاربر واردشده باشد و `isOtherInstallment=true` ارسال شود. `get_loan_owner_info` برای استعلام صاحب تسهیلات است. با `add_installment_payment_other` می‌توانید تسهیلات را در فهرست ذخیره‌شدهٔ خود ثبت و سپس با APIهای مربوط خواندن، ویرایش یا حذف کنید. صرف دانستن شمارهٔ تسهیلاتِ کاربر دیگر، مجوز خواندن ریز اقساط او از API عادی نیست.

`set_loan_auto_payment` تنظیم برداشت خودکار را ذخیره می‌کند؛ زمان‌بند برداشت روز سررسید در این شبیه‌ساز اجرا نمی‌شود. فعال‌کردن این گزینه به‌تنهایی موجودی یا اقساط را تغییر نمی‌دهد.



`LoanList` تسهیلات مشتری را می‌دهد؛ `GetInstallments` ردیف اقساط و جمع‌ها را می‌خواند؛ `Pay` از سپرده مبدأ پرداخت می‌کند. برای دیدن اقساط پرداخت‌شده و پرداخت‌نشده، از `installmentType` با معنای دقیق جدول همان API استفاده کنید. در خروجی، پرداخت جزئی همچنان مانده پرداخت‌نشده دارد.

در این نسخه، برای تسهیلات دارای مانده، تعداد و مبلغ سررسیدشده فقط وقتی برنامه معتبر سررسید در داده شبیه‌ساز وجود داشته باشد محاسبه می‌شوند: مانده ردیف باید مثبت و تاریخ سررسید باید کوچک‌تر یا مساوی تاریخ روز تهران باشد. قسط سررسید امروز نیز در این جمع قرار می‌گیرد؛ این مرز روزانه سیاست شبیه‌ساز است و بانک ساعت قطع روز را در سند تعیین نکرده است. بدون برنامه معتبر و با مانده پرداخت‌نشده، دو جمع nullable سررسید `null` هستند. این مقدار به معنی «داده تاریخ نداریم» است و نباید به صفر یا «بدون بدهی معوق» تبدیل شود. اگر کل تسهیلات تسویه شده باشد، هر دو جمع صفرند حتی اگر برنامه تاریخ وجود نداشته باشد. `delayDay` هر ردیف از داده fixture می‌آید و در این اصلاح از تاریخ سررسید به‌صورت پویا محاسبه نمی‌شود؛ ممکن است با وجود سررسیدشدن، صفر بماند. جریمه و تخفیف بانکی نیز مدل مالی کامل ندارند.

فعال‌کردن پرداخت خودکار، تنظیم را ذخیره می‌کند؛ موتور اجرای زمان‌بندی‌شده پرداخت در این بسته وجود ندارد. فهرست تسهیلات دیگران یک فهرست شخصی ذخیره‌شده است و افزودن ردیف به آن، پرداخت انجام نمی‌دهد.

<a id="op-get_loan_list"></a>

### API 042 — دریافت فهرست تسهیلات

شناسه قرارداد: `get_loan_list`

فهرست تسهیلات مشتری را با مشخصات اصلی، نوع و وضعیت هر تسهیلات برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Installment/LoanList` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فهرست براساس مالک Bearer انتخاب می‌شود. loanStateTypes و صفحه‌بندی براساس جدول ورودی ارسال شوند.

**رفتار و اثر بر وضعیت:** تسهیلات مشتری را با مانده، وضعیت تسویه و تنظیم پرداخت خودکار صفحه‌بندی می‌کند؛ بسیاری از جزئیات فرعی مقادیر قالب مصنوعی دارند.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["pageNumber", "pageSize", "loanStateTypes"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.pageNumber` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره صفحه | Installment.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: pageNumber |
| `$.pageSize` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد در هر صفحه | Installment.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: pageSize |
| `$.loanStateTypes` | اصلی | `integer enum [1, 2, 3]` | بله | خیر | enum=[1,2,3] | فیلتر وضعیت تسهیلات. در اجرای محلی 1=همه، 2=تسویه‌شده، 3=دارای مانده پرداخت‌نشده است. | Installment.pdf؛ صفحه 5؛ جدول 2؛ نام جدول: loanStateTypes |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 5, 6, 7, 8 |
| `$.data.loanListBeans` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | LoanListIfo طبق جدول | Installment.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: loanListBeans |
| `$.data.loanListBeans[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | LoanListIfo طبق جدول | Installment.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: loanListBeans |
| `$.data.loanListBeans[].cbLoanNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: cbLoanNumber |
| `$.data.loanListBeans[].branchCode` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد شعبه | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: branchCode |
| `$.data.loanListBeans[].branchName` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: branchName |
| `$.data.loanListBeans[].currency` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | ار ز | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: currency |
| `$.data.loanListBeans[].loanNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: loanNumber |
| `$.data.loanListBeans[].LoanTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | LoanType عنوان متنی | Installment.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: LoanTypeTitle |
| `$.data.loanListBeans[].LoanStateTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | LoanState عنوان متنی | Installment.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: LoanStateTitle |
| `$.data.loanListBeans[].beginDate` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: beginDate |
| `$.data.loanListBeans[].endDate` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: endDate |
| `$.data.loanListBeans[].amount` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: amount |
| `$.data.loanListBeans[].preAmount` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: preAmount |
| `$.data.loanListBeans[].loanRemainder` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: loanRemainder |
| `$.data.loanListBeans[].payNumber` | `anyOf[1]` | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 6؛ جدول 3؛ نام جدول: payNumber |
| `$.data.loanListBeans[].states` | `anyOf[1]` | `integer enum [1, 2, 3, 4, 5, 6, 7, 8, 9]` | بله | خیر | enum=[1,2,3,4,5,6,7,8,9] | enum وضعیت تسهیلات طبق قرارداد. شبیه‌ساز 1 را برای وجود مانده و 2 را برای تسویه کامل تولید می‌کند؛ این نگاشت اجرای محلی را نشان می‌دهد. | Installment.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: states |
| `$.data.loanListBeans[].type` | `anyOf[1]` | `integer enum [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]` | بله | خیر | enum=[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18] | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحات 5, 6, 7, 8 |
| `$.data.loanListBeans[].isActiveInstallmentsAutoPayment` | `anyOf[1]` | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | وضعیت فعال‌بودن تنظیم پرداخت خودکار اقساط. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 7؛ جدول 1؛ نام جدول: isActiveInstallmentsAutoPayment |
| `$.data.totalRecord` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل رکوردها | Installment.pdf؛ صفحه 6؛ جدول 2؛ نام جدول: totalRecord |

#### نکته قرارداد و حدود این شبیه‌سازی

- دو کلید LoanTypeTitle و LoanStateTitle با حرف بزرگ در جدول و JSON سند آمده‌اند و باید دقیقاً با همین نوشتار حفظ شوند.
- مبدأ صفحه‌بندی، معنای pageSize=0 و واحد زمان در سند روشن نیست. صفحه صفرم، اندازه پیش‌فرض ۲۰ و ثانیه Unix سیاست محلی هستند.
- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 5، 6، 7، 8
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_loan_list`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-get_loan_detail"></a>

### API 043 — دریافت جزئیات تسهیلات

شناسه قرارداد: `get_loan_detail`

اطلاعات جزئی یک تسهیلات، وضعیت، مبالغ و اطلاعات مرتبط با آن را برای نمایش یا تصمیم‌گیری در جریان پرداخت دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Installment/LoanDetail` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** loanNumber یک تسهیلات قابل دسترس مشتری باشد؛ hasDetail مطابق مدل درخواست ارسال شود.

**رفتار و اثر بر وضعیت:** شماره تسهیلات و سپرده مرتبط با پرداخت آن را برمی‌گرداند؛ تمام جزئیات مالی تسهیلات در این پاسخ تعریف نشده‌اند و باید LoanList و GetInstallments را نیز بخوانید.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["loanNumber", "hasDetail"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.loanNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: loanNumber |
| `$.hasDetail` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | دریافت جزئیات | Installment.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: hasDetail |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 17, 18 |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | Installment.pdf؛ صفحه 18؛ جدول 1؛ نام جدول: depositNumber |
| `$.data.loanNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 17؛ جدول 2؛ نام جدول: loanNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- پارامتر hasDetail در schema پذیرفته می‌شود، اما رفتار فعلی محلی با تغییر آن گسترده‌تر نمی‌شود؛ خروجی همان loanNumber و depositNumber است.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 17، 18
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_loan_detail`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-get_installments"></a>

### API 044 — دریافت فهرست اقساط

شناسه قرارداد: `get_installments`

جزئیات اقساط یک تسهیلات شامل ردیف‌های پرداخت، تعداد و مبالغ پرداخت‌شده/پرداخت‌نشده و سررسیدگذشته را برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Installment/GetInstallments` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** loanNumber مجاز باشد. installmentType فیلتر ردیف‌هاست؛ جمع‌ها را با معنای خودشان و null بودن داده سررسید تفسیر کنید، نه صرفاً مجموع صفحه نمایش‌داده‌شده.

**رفتار و اثر بر وضعیت:** ردیف‌های پرداخت‌شده/پرداخت‌نشده را فیلتر و صفحه‌بندی می‌کند و جمع پرداخت و مانده را از وضعیت فعلی می‌سازد. در حضور برنامه معتبر سررسید، countOfMaturedUnpaid تعداد ردیف‌های با مانده مثبت و تاریخ سررسید تا روز جاری تهران و totalMaturedUnpaidAmount جمع مانده همان ردیف‌هاست. با مانده مثبت و بدون برنامه معتبر، این دو مقدار null هستند؛ برای تسهیلات کاملاً تسویه‌شده هر دو صفرند. جریمه و تخفیف صفر و delayDay همان مقدار fixture باقی می‌ماند.

**خطاهای محتمل محلی:** شماره تسهیلات نامجاز، نوع فیلتر یا صفحه‌بندی نامعتبر رد می‌شود. نبود برنامه معتبر تاریخ، خطای HTTP نیست: جمع‌های nullable سررسید null برمی‌گردند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["loanNumber", "pageNumber", "pageSize", "installmentType"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.loanNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: loanNumber |
| `$.pageNumber` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره صفحه | Installment.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: pageNumber |
| `$.pageSize` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد در هر صفحه | Installment.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: pageSize |
| `$.installmentType` | اصلی | `integer enum [1, 2, 3]` | بله | خیر | enum=[1,2,3] | فیلتر نوع قسط. در اجرای محلی: 1=همه ردیف‌ها، 2=کاملاً پرداخت‌شده، 3=دارای مانده پرداخت‌نشده. ردیف دارای پرداخت جزئی در گروه 3 قرار می‌گیرد. | Installment.pdf؛ صفحه 8؛ جدول 2؛ نام جدول: installmentType |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 8, 9, 10, 11 |
| `$.data.cbLoanNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: cbLoanNumber |
| `$.data.currency` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | ار ز | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: currency |
| `$.data.automaticPaymentAccountNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | حساب انتخاب‌شده برای پرداخت خودکار. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: automaticPaymentAccountNumber |
| `$.data.totalRecord` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تعداد همه ردیف‌های منطبق با installmentType پیش از صفحه‌بندی؛ لزوماً برابر تعداد loanRows همین صفحه نیست. | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: totalRecord |
| `$.data.countOfPaid` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تعداد ردیف‌هایی که مانده پرداخت‌نشده آن‌ها صفر است؛ پرداخت جزئی در این تعداد شمرده نمی‌شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: countOfPaid |
| `$.data.countOfUnpaid` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تعداد ردیف‌های دارای مانده مثبت، شامل ردیف‌هایی که بخشی از آن‌ها پرداخت شده است؛ این شمارش به‌تنهایی سررسید را مشخص نمی‌کند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: countOfUnpaid |
| `$.data.countOfMaturedUnpaid` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تعداد اقساط دارای مانده مثبت که طبق برنامه معتبر تا تاریخ امروز تهران سررسید شده‌اند. با مانده مثبت و برنامه نامعتبر null؛ با تسویه کامل صفر است. سررسید امروز نیز شمرده می‌شود؛ این مرز روزانه سیاست محلی است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: countOfMaturedUnpaid |
| `$.data.penalty` | اصلی | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | جمع جریمه اعلام‌شده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: penalty |
| `$.data.amount` | اصلی | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: amount |
| `$.data.discount` | اصلی | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تخفیف اعلام‌شده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: discount |
| `$.data.totalPaidAmount` | اصلی | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | جمع همه مبلغ‌های پرداخت‌شده ردیف‌های تسهیلات، شامل پرداخت جزئی؛ مستقل از فیلتر/صفحه ردیف‌های نمایشی. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: totalPaidAmount |
| `$.data.totalUnpaidAmount` | اصلی | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | جمع مانده پرداخت‌نشده همه ردیف‌های تسهیلات، مستقل از فیلتر/صفحه؛ شامل اقساط آینده نیز هست. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: totalUnpaidAmount |
| `$.data.totalMaturedUnpaidAmount` | اصلی | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | جمع مانده پرداخت‌نشده همان اقساط سررسیدشده؛ با پرداخت جزئی، فقط مانده باقی‌مانده جمع می‌شود. با مانده مثبت و برنامه نامعتبر null؛ با تسویه کامل صفر است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: totalMaturedUnpaidAmount |
| `$.data.state` | اصلی | `integer enum [1, 2, 3, 4, 5, 6, 7, 8, 9]` | بله | خیر | enum=[1,2,3,4,5,6,7,8,9] | EnumLoanState : 1,2,3,4,5,6,7,8,9 | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: state |
| `$.data.loanRows` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | LoanRowBean طبق جدول | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: loanRows |
| `$.data.loanRows[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | LoanRowBean طبق جدول | Installment.pdf؛ صفحه 9؛ جدول 2؛ نام جدول: loanRows |
| `$.data.loanRows[].payStatus` | `anyOf[1]` | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت پرداخت ردیف. در اجرای محلی 0=بدون پرداخت، 1=تسویه کامل، 2=پرداخت جزئی؛ مقدار 3 در enum قرارداد مجاز است اما معنای اجرایی آن در سناریوی فعلی تعریف نشده است. | Installment.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: payStatus |
| `$.data.loanRows[].penaltyAmount` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مبلغ جریمه ردیف قسط. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: penaltyAmount |
| `$.data.loanRows[].unpaidAmount` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مانده پرداخت‌نشده. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: unpaidAmount |
| `$.data.loanRows[].payedAmount` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مبلغ پرداخت‌شده با املای عین سند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: payedAmount |
| `$.data.loanRows[].delayDay` | `anyOf[1]` | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تعداد روز تأخیرِ اعلام‌شده در ردیف. در این نسخه مقدار fixture است و از برنامه سررسید به‌صورت پویا بازمحاسبه نمی‌شود؛ صفر این فیلد دلیل نبود قسط سررسیدشده نیست. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: delayDay |
| `$.data.loanRows[].payDate` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تاریخ پرداخت قسط. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 8, 9, 10, 11 |

#### نکته قرارداد و حدود این شبیه‌سازی

- مبدأ صفحه‌بندی، معنای pageSize=0 و واحد زمان در سند روشن نیست. صفحه صفرم، اندازه پیش‌فرض ۲۰ و ثانیه Unix سیاست محلی هستند.
- در تسهیلات دارای مانده و بدون برنامه معتبر سررسید، null به معنی نبود داده کافی است؛ تسویه کامل جمع سررسید را صفر می‌کند. معیار «سررسید امروز هم مشمول است» سیاست شبیه‌ساز است. فرمول بانکی جریمه، تخفیف و محاسبه دیرکرد مالی پیاده نشده و delayDay نیز پویا از برنامه محاسبه نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 8، 9، 10، 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_installments`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-get_loan_owner_info"></a>

### API 045 — استعلام صاحب تسهیلات

شناسه قرارداد: `get_loan_owner_info`

با شماره تسهیلات، هویت و مشخصات صاحب آن را پیش از پرداخت یا ثبت تسهیلات دیگران استعلام می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Installment/GetLoanOwnerInfo` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** loanNumber تسهیلات شناخته‌شده در داده آزمایشی باشد؛ این استعلام قبل از پرداخت تسهیلات دیگری قابل استفاده است.

**رفتار و اثر بر وضعیت:** مالک تسهیلات را از داده مصنوعی پیدا و مشخصات او را برمی‌گرداند؛ birthDate ثابت صفر است.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["loanNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.loanNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 13؛ جدول 3؛ نام جدول: loanNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 13, 14, 15 |
| `$.data.loanNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 13؛ جدول 3؛ نام جدول: loanNumber |
| `$.data.cif` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: cif |
| `$.data.customerFatherName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: customerFatherName |
| `$.data.customerCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: customerCode |
| `$.data.customerName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: customerName |
| `$.data.ssn` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: ssn |
| `$.data.birthDate` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: birthDate |
| `$.data.legal` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Installment.pdf؛ صفحه 14؛ جدول 2؛ نام جدول: legal |

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 13، 14، 15
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_loan_owner_info`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-pay_installment"></a>

### API 046 — پرداخت قسط

شناسه قرارداد: `pay_installment`

مبلغ یک پرداخت قسط را از سپرده مشخص به تسهیلات موردنظر تخصیص می‌دهد؛ پرچم‌های پرداخت تسهیلات دیگران و ذخیره شماره تسهیلات بخشی از ورودی‌اند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Installment/Pay` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ متعلق به مشتری، مبلغ مثبت و در حد مانده بدهی/موجودی باشد؛ isOtherInstallment با مالک واقعی تسهیلات تطبیق داشته باشد. saveLoanNumber فقط ذخیره شماره را کنترل می‌کند.

**رفتار و اثر بر وضعیت:** از سپرده مشتری برداشت و مانده اقساط خود یا دیگری را کم می‌کند؛ بدون افزونه نگهبان محلی، تخصیص از ابتدای فهرست اقساط است.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["additionalDescription", "loanNumber", "depositNumber", "amount", "isOtherInstallment", "saveLoanNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.additionalDescription` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات تکمیلی | Installment.pdf؛ صفحه 11؛ جدول 3؛ نام جدول: additionalDescription |
| `$.loanNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 11؛ جدول 3؛ نام جدول: loanNumber |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | Installment.pdf؛ صفحه 11؛ جدول 3؛ نام جدول: depositNumber |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Installment.pdf؛ صفحه 11؛ جدول 3؛ نام جدول: amount |
| `$.isOtherInstallment` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | قسط تسهیلات دیگران | Installment.pdf؛ صفحه 11؛ جدول 3؛ نام جدول: isOtherInstallment |
| `$.saveLoanNumber` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | ذخیره‌ی شماره تسهیلات | Installment.pdf؛ صفحه 11؛ جدول 3؛ نام جدول: saveLoanNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 11, 12, 13 |
| `$.data.transactionId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی تراکنش | Installment.pdf؛ صفحه 12؛ جدول 4؛ نام جدول: transactionId |

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 11، 12، 13
- قرارداد اجرایی: `contracts/operations.json`، ردیف `pay_installment`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-set_loan_auto_payment"></a>

### API 047 — فعال‌سازی پرداخت خودکار اقساط

شناسه قرارداد: `set_loan_auto_payment`

سپرده مشخص را برای پرداخت خودکار تسهیلات فعال می‌کند. در این سند پارامتری برای خاموش‌کردن پرداخت خودکار وجود ندارد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Installment/LoanAutoPayment` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** تسهیلات و سپرده هر دو متعلق به مشتری باشند. ورودی documented برای غیرفعال‌سازی auto وجود ندارد.

**رفتار و اثر بر وضعیت:** مالکیت تسهیلات/سپرده را بررسی و تنظیم auto=True و سپرده پرداخت را ذخیره می‌کند؛ اجرای زمان‌بندی‌شده پرداخت در این ماژول وجود ندارد.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["depositNumber", "loanNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | Installment.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: depositNumber |
| `$.loanNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: loanNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 15, 16 |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | Installment.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: depositNumber |
| `$.data.loanNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 15؛ جدول 3؛ نام جدول: loanNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- تنظیم پایدار می‌شود؛ موتور زمان‌بندی اجرای اعلان/پرداخت در این شبیه‌ساز وجود ندارد. سند نیز قرارداد زمان‌بند را کامل نکرده است.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 15، 16
- قرارداد اجرایی: `contracts/operations.json`، ردیف `set_loan_auto_payment`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-add_installment_payment_other"></a>

### API 048 — ثبت تسهیلات دیگران

شناسه قرارداد: `add_installment_payment_other`

شماره تسهیلات متعلق به دیگری را همراه عنوان در فهرست شخصی مشتری ذخیره می‌کند؛ به‌خودی‌خود پرداختی انجام نمی‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/InstallmentsPaymentOther/AddInstallmentPaymentOther` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** تسهیلات در داده آزمایشی موجود باشد و شماره آن قبلاً در فهرست شخصی ذخیره نشده باشد.

**رفتار و اثر بر وضعیت:** تسهیلات موجود را با عنوان در فهرست تسهیلات ذخیره‌شده مشتری اضافه می‌کند و تکرار همان شماره را رد می‌کند.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.title` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | عنوان | Installment.pdf؛ صفحه 18؛ جدول 4؛ نام جدول: title |
| `$.loanNumber` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | شماره تسهیلات | Installment.pdf؛ صفحه 18؛ جدول 1؛ نام جدول: loanNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 18, 19 |

#### نکته قرارداد و حدود این شبیه‌سازی

- سند تسهیلات ذخیره‌شده دیگران صراحتاً ساختار data را تعریف‌نشده اعلام می‌کند. شکل پاسخ CRUD شبیه‌ساز قرارداد تأییدشده بانک نیست.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 18، 19
- قرارداد اجرایی: `contracts/operations.json`، ردیف `add_installment_payment_other`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-get_installments_others"></a>

### API 049 — فهرست تسهیلات ذخیره‌شده دیگران

شناسه قرارداد: `get_installments_others`

فهرست تسهیلات دیگرانی را که مشتری قبلاً ذخیره کرده است دریافت می‌کند؛ شکل دقیق data در سند تعریف نشده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/InstallmentsPaymentOther/GetInstallmentsOthers` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فهرست شخصی متعلق به مالک توکن خوانده می‌شود؛ داده یک مشتری برای دیگری قابل مشاهده نیست.

**رفتار و اثر بر وضعیت:** فهرست تسهیلات ذخیره‌شده متعلق به مشتری را برمی‌گرداند؛ شکل دقیق data قرارداد بانک در مستند تعریف نشده است.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 19, 20 |

#### نکته قرارداد و حدود این شبیه‌سازی

- سند تسهیلات ذخیره‌شده دیگران صراحتاً ساختار data را تعریف‌نشده اعلام می‌کند. شکل پاسخ CRUD شبیه‌ساز قرارداد تأییدشده بانک نیست.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 19، 20
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_installments_others`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-update_installments_other"></a>

### API 050 — ویرایش تسهیلات ذخیره‌شده دیگران

شناسه قرارداد: `update_installments_other`

اطلاعات ردیف تسهیلات ذخیره‌شده دیگران را طبق فیلدهای ورودی ویرایش می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `PUT http://192.168.250.199:7060/Bank/v2/InstallmentsPaymentOther/UpdateInstallmentsOther` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** installmentsOtherId از فهرست ذخیره‌شده خود مشتری باشد؛ عنوان جدید مطابق schema باشد.

**رفتار و اثر بر وضعیت:** عنوان رکورد تسهیلات ذخیره‌شده مشتری را تغییر می‌دهد.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["installmentsOtherId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.installmentsOtherId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی تسهیلات دیگران | Installment.pdf؛ صفحه 21؛ جدول 4؛ نام جدول: installmentsOtherId |
| `$.title` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | عنوان نام در جدول سند: Title؛ نام مصرفی این schema: title. | Installment.pdf؛ صفحه 21؛ جدول 4؛ نام جدول: Title |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 21, 22 |

#### نکته قرارداد و حدود این شبیه‌سازی

- سند تسهیلات ذخیره‌شده دیگران صراحتاً ساختار data را تعریف‌نشده اعلام می‌کند. شکل پاسخ CRUD شبیه‌ساز قرارداد تأییدشده بانک نیست.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 21، 22
- قرارداد اجرایی: `contracts/operations.json`، ردیف `update_installments_other`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="op-delete_installments_other"></a>

### API 051 — حذف تسهیلات ذخیره‌شده دیگران

شناسه قرارداد: `delete_installments_other`

یک ردیف تسهیلات ذخیره‌شده دیگران را از فهرست شخصی مشتری حذف می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `DELETE http://192.168.250.199:7060/Bank/v2/InstallmentsPaymentOther/DeleteInstallmentsOther` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** installmentsOtherId متعلق به فهرست شخصی خود مشتری باشد؛ حذف این رکورد، تسهیلات اصلی یا بدهی را حذف نمی‌کند.

**رفتار و اثر بر وضعیت:** رکورد تسهیلات ذخیره‌شده متعلق به مشتری را حذف می‌کند.

**خطاهای محتمل محلی:** تسهیلات یا سپرده غیرمجاز، مبلغ نامعتبر یا بیش از مانده، عدم تطبیق isOtherInstallment، رکورد ذخیره‌شده تکراری/ناموجود یا صفحه‌بندی نامعتبر؛ فقط کنترل‌های مرتبط با همان عملیات اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["installmentsOtherId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.installmentsOtherId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی تسهیلات دیگران | Installment.pdf؛ صفحه 20؛ جدول 4؛ نام جدول: installmentsOtherId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Installment.pdf؛ صفحات 20, 21 |

#### نکته قرارداد و حدود این شبیه‌سازی

- سند تسهیلات ذخیره‌شده دیگران صراحتاً ساختار data را تعریف‌نشده اعلام می‌کند. شکل پاسخ CRUD شبیه‌ساز قرارداد تأییدشده بانک نیست.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S12](#source-s12) `Installment.pdf`، صفحات فیزیکی 20، 21
- قرارداد اجرایی: `contracts/operations.json`، ردیف `delete_installments_other`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/simulator.py`، تابع `installments`.

---

<a id="group-card_status"></a>

## ۵. تغییر وضعیت کارت

ابتدا برای شماره موبایل مشتری OTP بگیرید و سپس کارت متعلق به همان مشتری را همراه OTP و وضعیت بفرستید. نگاشت `true/1` به فعال و `false/0` به مسدود موقت، تصمیم آزمایشی این شبیه‌ساز است؛ سند عدد و boolean را با هم به‌کار برده و enum جامع وضعیت‌های بانک را نداده است.

<a id="op-send_card_status_otp"></a>

### API 052 — ارسال رمز یکبار مصرف تغییر وضعیت کارت

شناسه قرارداد: `send_card_status_otp`

فقط کد یکبارمصرف تغییر وضعیت کارت را ارسال می‌کند؛ وضعیت کارت در این مرحله تغییر نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Card/ChangeCardStatusSendOtp` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** mobileNumber با مالک Bearer مطابق باشد؛ این مرحله خود وضعیت کارت را تغییر نمی‌دهد.

**رفتار و اثر بر وضعیت:** تطبیق شماره همراه مشتری را بررسی و رمز تغییر وضعیت کارت ایجاد می‌کند.

**خطاهای محتمل محلی:** عدم تطبیق موبایل/مالکیت کارت، OTP نادرست یا وضعیت خارج از مدل محلی. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["mobileNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.mobileNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | ChangeCardStatus.docx؛ جدول 6؛ نام جدول: mobileNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) | ChangeCardStatus.docx؛ جدول 7؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S02](#source-s02) `ChangeCardStatus.docx`، بخش `API name: [POST] Bank/v2/Card/ChangeCardStatusSendOtp`، جدول درخواست 6، جدول پاسخ 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_card_status_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/mobile_card.py`، تابع `dispatch`.

---

<a id="op-verify_card_status_otp"></a>

### API 053 — تایید رمز و تغییر وضعیت کارت

شناسه قرارداد: `verify_card_status_otp`

OTP، شماره کارت و وضعیت مقصد را می‌گیرد؛ پس از تأیید، کارت را فعال یا موقتاً مسدود می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Card/ChangeCardStatusVerifyOtp` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** pan کارت مشتری و OTP تغییر وضعیت همان نشست باشد؛ status باید شکل قابل پشتیبانی محلی یعنی true/1 یا false/0 داشته باشد.

**رفتار و اثر بر وضعیت:** مالکیت کارت و رمز را بررسی و وضعیت موقت فعال/مسدود را با قرارداد محلی true/1 و false/0 اعمال می‌کند.

**خطاهای محتمل محلی:** عدم تطبیق موبایل/مالکیت کارت، OTP نادرست یا وضعیت خارج از مدل محلی. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["status", "otp", "pan"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.status` | اصلی | `number \| boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | Conflicting document: number in table/example, true/false in prose. Never coerce on the wire. | ChangeCardStatus.docx؛ جدول 10؛ نام جدول: status |
| `$.otp` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یکبار مصرف | ChangeCardStatus.docx؛ جدول 10؛ نام جدول: otp |
| `$.pan` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره کارت | ChangeCardStatus.docx؛ جدول 10؛ نام جدول: pan |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChangeCardStatusVerifyOtpResponse) | ChangeCardStatus.docx؛ جدول 11؛ نام جدول: data |
| `$.data.message` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پیام | ChangeCardStatus.docx؛ جدول 11؛ نام جدول: message |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- متن وضعیت کارت true/false می‌گوید و جدول number و نمونه ۱ است. فعال=true/1 و مسدودموقت=false/0 نگاشت محلی است و تأیید بانک لازم دارد.
- نگاشت 0/1 به انسداد موقت/فعال محلی است؛ سایر وضعیت‌های بانکی پشتیبانی رفتاری ندارند.

#### منابع اصلی و محل قرارداد

- [S02](#source-s02) `ChangeCardStatus.docx`، بخش `API name: [POST] Bank/v2/Card/ChangeCardStatusVerifyOtp`، جدول درخواست 10، جدول پاسخ 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `verify_card_status_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/mobile_card.py`، تابع `dispatch`.

---

<a id="group-facility_score"></a>

## ۶. امتیاز و انتقال امتیاز تسهیلات

هر شش عملیات، داده و امتیاز آزمایشی دارند و شکل دقیق `data` در اسناد بانک تعریف نشده است. ابتدا امتیاز و نوع نسبت محلی را بخوانید؛ سپس استعلام انتقال، ارسال OTP و تأیید را با همان `refrenceCode` ادامه دهید. انتقال امتیاز در این شبیه‌ساز مانده امتیاز را تغییر می‌دهد و انتقال ریالی نیست. خروجی‌های محلی و کد نسبت `DEMO` قرارداد نهایی بانک محسوب نمی‌شوند.

<a id="op-get_facility_score_summary"></a>

### API 054 — دریافت امتیاز تسهیلات

شناسه قرارداد: `get_facility_score_summary`

خلاصه امتیاز تسهیلات مشتری را دریافت می‌کند؛ ساختار دقیق نتیجه در سند ارائه نشده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/Bank/FacilityScore` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer مشتری فعال کافی است؛ فرمول امتیاز و شکل خروجی از داده محلی می‌آید.

**رفتار و اثر بر وضعیت:** جمع امتیاز مصنوعی سپرده‌های مشتری را برمی‌گرداند؛ شکل data و فرمول واقعی بانک معلوم نیست.

**خطاهای محتمل محلی:** عدم مالکیت مبدأ، ناسازگاری هویت و حساب مقصد، امتیاز ناکافی، کد نسبت نامعتبر، مرجع انتقال یا OTP نامعتبر؛ فقط کنترل‌های مربوط به همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | FacilityScore.docx؛ جدول 5؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- خروجی هر شش سرویس امتیاز تسهیلات تعریف‌نشده است. refrenceCode عین غلط املایی سند حفظ شده؛ مقدار امتیاز، رابطه و شکل مرجع محلی هستند.
- data مستند مدل نشده؛ خروجی simulationOnly و امتیازها/کد نسبت انتخاب محلی‌اند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S09](#source-s09) `FacilityScore.docx`، بخش `API name: [GET] Bank/v2/Bank/FacilityScore`، جدول پاسخ 5
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_facility_score_summary`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/facility.py`، تابع `dispatch`.

---

<a id="op-get_facility_score"></a>

### API 055 — دریافت جزئیات امتیاز تسهیلات

شناسه قرارداد: `get_facility_score`

جزئیات امتیاز تسهیلات مشتری را دریافت می‌کند؛ شکل data نیازمند قرارداد تکمیلی بانک است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/Bank/GetFacilityScore` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer مشتری فعال کافی است؛ امتیاز هر سپرده را از خروجی همان جلسه بخوانید.

**رفتار و اثر بر وضعیت:** امتیاز و امتیاز قابل انتقال آزمایشی را برای هر سپرده برمی‌گرداند.

**خطاهای محتمل محلی:** عدم مالکیت مبدأ، ناسازگاری هویت و حساب مقصد، امتیاز ناکافی، کد نسبت نامعتبر، مرجع انتقال یا OTP نامعتبر؛ فقط کنترل‌های مربوط به همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | FacilityScore.docx؛ جدول 7؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- خروجی هر شش سرویس امتیاز تسهیلات تعریف‌نشده است. refrenceCode عین غلط املایی سند حفظ شده؛ مقدار امتیاز، رابطه و شکل مرجع محلی هستند.
- data مستند مدل نشده؛ خروجی simulationOnly و امتیازها/کد نسبت انتخاب محلی‌اند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S09](#source-s09) `FacilityScore.docx`، بخش `API name: [GET] Bank/v2/Bank/GetFacilityScore`، جدول پاسخ 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_facility_score`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/facility.py`، تابع `dispatch`.

---

<a id="op-get_facility_relation_types"></a>

### API 056 — فهرست انواع نسبت (انتقال امتیاز)

شناسه قرارداد: `get_facility_relation_types`

فهرست نسبت‌های تعریف‌شده برای انتقال امتیاز تسهیلات را دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/Bank/GetRelationTypes` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فهرست فقط کد نسبت آزمایشی را معرفی می‌کند؛ استفاده از DEMO به‌عنوان کد واقعی بانک مجاز به استنتاج نیست.

**رفتار و اثر بر وضعیت:** یک کد نسبت DEMO برمی‌گرداند؛ این کد به‌عنوان کد بانک معرفی نشده است.

**خطاهای محتمل محلی:** عدم مالکیت مبدأ، ناسازگاری هویت و حساب مقصد، امتیاز ناکافی، کد نسبت نامعتبر، مرجع انتقال یا OTP نامعتبر؛ فقط کنترل‌های مربوط به همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | FacilityScore.docx؛ جدول 9؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- خروجی هر شش سرویس امتیاز تسهیلات تعریف‌نشده است. refrenceCode عین غلط املایی سند حفظ شده؛ مقدار امتیاز، رابطه و شکل مرجع محلی هستند.
- data مستند مدل نشده؛ خروجی simulationOnly و امتیازها/کد نسبت انتخاب محلی‌اند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S09](#source-s09) `FacilityScore.docx`، بخش `API name: [GET] Bank/v2/Bank/GetRelationTypes`، جدول پاسخ 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_facility_relation_types`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/facility.py`، تابع `dispatch`.

---

<a id="op-inquiry_facility_score"></a>

### API 057 — استعلام انتقال امتیاز تسهیلات

شناسه قرارداد: `inquiry_facility_score`

انتقال امتیاز از حساب مبدأ به کد ملی/حساب مقصد را با مقدار امتیاز و نسبت بررسی می‌کند و زمینه مراحل تأیید را آماده می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Bank/InquiryFacilityScore` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ متعلق به مشتری، کد ملی و حساب مقصد منطبق و امتیاز قابل انتقال کافی باشد؛ کد نسبت و نوع سپرده از داده محلی انتخاب شوند.

**رفتار و اثر بر وضعیت:** مالکیت مبدأ، هویت مقصد و مانده امتیاز را بررسی و مرجع درخواست انتقال امتیاز ایجاد می‌کند.

**خطاهای محتمل محلی:** عدم مالکیت مبدأ، ناسازگاری هویت و حساب مقصد، امتیاز ناکافی، کد نسبت نامعتبر، مرجع انتقال یا OTP نامعتبر؛ فقط کنترل‌های مربوط به همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sourceAccountNumber", "destinationNationalCode", "destinationAccountNumber", "mainScore", "transferScore"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sourceAccountNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | Required - شماره حساب مبدا | FacilityScore.docx؛ جدول 11؛ نام جدول: sourceAccountNumber |
| `$.destinationNationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | Required - کد ملی مقصد | FacilityScore.docx؛ جدول 11؛ نام جدول: destinationNationalCode |
| `$.destinationAccountNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | Required - شماره حساب مقصد | FacilityScore.docx؛ جدول 11؛ نام جدول: destinationAccountNumber |
| `$.mainScore` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | Required - امتیاز اصلی | FacilityScore.docx؛ جدول 11؛ نام جدول: mainScore |
| `$.transferScore` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | Required - امتیاز قابل انتقال | FacilityScore.docx؛ جدول 11؛ نام جدول: transferScore |
| `$.depositType` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | نوع سپرده | FacilityScore.docx؛ جدول 11؛ نام جدول: depositType |
| `$.relationTypeCode` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | کد نسبت | FacilityScore.docx؛ جدول 11؛ نام جدول: relationTypeCode |
| `$.description` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | توضیحات | FacilityScore.docx؛ جدول 11؛ نام جدول: description |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | FacilityScore.docx؛ جدول 12؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- خروجی هر شش سرویس امتیاز تسهیلات تعریف‌نشده است. refrenceCode عین غلط املایی سند حفظ شده؛ مقدار امتیاز، رابطه و شکل مرجع محلی هستند.
- data مستند مدل نشده؛ خروجی simulationOnly و امتیازها/کد نسبت انتخاب محلی‌اند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S09](#source-s09) `FacilityScore.docx`، بخش `API name: [POST] Bank/v2/Bank/InquiryFacilityScore`، جدول درخواست 11، جدول پاسخ 12
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_facility_score`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/facility.py`، تابع `dispatch`.

---

<a id="op-send_facility_score_otp"></a>

### API 058 — ارسال رمز یکبار مصرف انتقال امتیاز

شناسه قرارداد: `send_facility_score_otp`

برای refrenceCode مرحله استعلام امتیاز، کد یکبارمصرف تأیید انتقال درخواست می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Bank/SendFacilityScoreOtp` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** refrenceCode از استعلام معتبر انتقال امتیاز همین نشست باشد؛ املا دقیقاً همین است.

**رفتار و اثر بر وضعیت:** برای مرجع معتبر انتقال امتیاز، رمز یکبارمصرف صادر می‌کند.

**خطاهای محتمل محلی:** عدم مالکیت مبدأ، ناسازگاری هویت و حساب مقصد، امتیاز ناکافی، کد نسبت نامعتبر، مرجع انتقال یا OTP نامعتبر؛ فقط کنترل‌های مربوط به همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["refrenceCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.refrenceCode` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | Required - کد مرجع | FacilityScore.docx؛ جدول 14؛ نام جدول: refrenceCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | FacilityScore.docx؛ جدول 15؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- خروجی هر شش سرویس امتیاز تسهیلات تعریف‌نشده است. refrenceCode عین غلط املایی سند حفظ شده؛ مقدار امتیاز، رابطه و شکل مرجع محلی هستند.
- data مستند مدل نشده؛ خروجی simulationOnly و امتیازها/کد نسبت انتخاب محلی‌اند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S09](#source-s09) `FacilityScore.docx`، بخش `API name: [POST] Bank/v2/Bank/SendFacilityScoreOtp`، جدول درخواست 14، جدول پاسخ 15
- قرارداد اجرایی: `contracts/operations.json`، ردیف `send_facility_score_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/facility.py`، تابع `dispatch`.

---

<a id="op-verify_facility_score_otp"></a>

### API 059 — تایید رمز یکبار مصرف انتقال امتیاز

شناسه قرارداد: `verify_facility_score_otp`

کد یکبارمصرف انتقال امتیاز را برای مرجع مربوط تأیید می‌کند؛ شکل دقیق پاسخ نهایی در سند تعریف نشده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Bank/VerifyFacilityScoreOtp` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** OTP متعلق به همان refrenceCode باشد؛ موجودی امتیاز در زمان تأیید دوباره کنترل می‌شود.

**رفتار و اثر بر وضعیت:** رمز و تغییرنکردن مانده امتیاز را کنترل و امتیاز مصنوعی را بین دو سپرده منتقل می‌کند.

**خطاهای محتمل محلی:** عدم مالکیت مبدأ، ناسازگاری هویت و حساب مقصد، امتیاز ناکافی، کد نسبت نامعتبر، مرجع انتقال یا OTP نامعتبر؛ فقط کنترل‌های مربوط به همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["refrenceCode", "otpCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.refrenceCode` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | Required - کد مرجع | FacilityScore.docx؛ جدول 17؛ نام جدول: refrenceCode |
| `$.otpCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | Required - رمز یکبار مصرف | FacilityScore.docx؛ جدول 17؛ نام جدول: otpCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | FacilityScore.docx؛ جدول 18؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- خروجی هر شش سرویس امتیاز تسهیلات تعریف‌نشده است. refrenceCode عین غلط املایی سند حفظ شده؛ مقدار امتیاز، رابطه و شکل مرجع محلی هستند.
- data مستند مدل نشده؛ خروجی simulationOnly و امتیازها/کد نسبت انتخاب محلی‌اند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S09](#source-s09) `FacilityScore.docx`، بخش `API name: [POST] Bank/v2/Bank/VerifyFacilityScoreOtp`، جدول درخواست 17، جدول پاسخ 18
- قرارداد اجرایی: `contracts/operations.json`، ردیف `verify_facility_score_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/facility.py`، تابع `dispatch`.

---

<a id="group-gift"></a>

## ۷. کارت هدیه، پیش‌فاکتور، صدور و پرداخت

طرح، متن، بسته‌بندی و مبلغ قابل شارژ از فهرست‌های همین شبیه‌ساز انتخاب می‌شوند. پیش‌فاکتور، صدور اولیه و تأیید پرداخت، وضعیت‌های متفاوت دارند. صدور اولیه OTP و شناسه‌های سفارش را می‌سازد؛ برداشت فقط در تأیید پرداخت رخ می‌دهد. برای `id` مرحله تأیید، فهرست یا جزئیات سفارش محلی را بخوانید؛ بانک رابطه این شناسه با `requestId` را روشن نکرده است. `requestId=0` برای پیش‌نویس جاری فقط قرارداد محلی است. اطلاعات پستی، مقررات، قیمت‌ها و گیرندگان از داده آزمایشی می‌آیند؛ چاپ و ارسال فیزیکی انجام نمی‌شود.

<a id="op-get_gift_card_agreements"></a>

### API 060 — دریافت قوانین و مقررات

شناسه قرارداد: `get_gift_card_agreements`

دریافت قوانین و مقررات را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/GiftCards/agreements` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer معتبر؛ متن صرفاً نمونه آزمایشی است.

**رفتار و اثر بر وضعیت:** متن مقررات مصنوعی کارت هدیه را برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `string \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | متن توافق نامه | GiftCard.docx؛ جدول 5؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [GET] Bank/v2/GiftCards/agreements`، جدول پاسخ 5
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_agreements`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_introduction"></a>

### API 061 — دریافت معرفی سرویس

شناسه قرارداد: `get_gift_card_introduction`

دریافت معرفی سرویس را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/GiftCards/introduction` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer معتبر؛ معرفی خدمت از محتوای آزمایشی می‌آید.

**رفتار و اثر بر وضعیت:** معرفی مصنوعی خدمت کارت هدیه را برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `string \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | متن معرفی | GiftCard.docx؛ جدول 7؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [GET] Bank/v2/GiftCards/introduction`، جدول پاسخ 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_introduction`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_design_availability"></a>

### API 062 — بررسی دسترس‌پذیری طرح کارت هدیه

شناسه قرارداد: `get_gift_card_design_availability`

بررسی در دسترس بودن طرح های کارت هدیه برای بررسی اینکه آیا حداقل یک طرح برای انتخاب در دسترس است یا خیر استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/GiftCards/designs/availability` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer معتبر؛ نبود مدل data و پاسخ null را به معنی پوشش تمام سناریوهای موجود/ناموجود بودن طرح تلقی نکنید.

**رفتار و اثر بر وضعیت:** پاسخ موفق با data=null می‌دهد؛ سند مدل داده دقیق ندارد و سناریوی ناموجود بودن همه طرح‌ها در fixture پیش‌فرض پیاده نشده است.

**خطاهای محتمل محلی:** در fixture پیش‌فرض شاخه منفی «هیچ طرحی موجود نیست» مدل نشده است؛ خطاهای مشترک احراز هویت و ساختار درخواست همچنان اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | null | GiftCard.docx؛ جدول 9؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- همیشه پاسخ موفق/null؛ سناریوی طرح غیرفعال در fixture پیش‌فرض وجود ندارد.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [GET] Bank/v2/GiftCards/designs/availability`، جدول پاسخ 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_design_availability`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_tags"></a>

### API 063 — موضوعات کارت هدیه

شناسه قرارداد: `get_gift_card_tags`

دریافت لیست موضوعات کارت هدیه برای دریافت لیست موضوعات کارت هدیه استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/Bank/v2/GiftCards/tags` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** موضوع‌های بازگشتی محلی را برای فراخوانی طرح/متن استفاده کنید.

**رفتار و اثر بر وضعیت:** یک موضوع مصنوعی کارت هدیه برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | anyOf[1].additionalProperties=false | RetrieveGiftCardSubjectsDto | GiftCard.docx؛ جدول 11؛ نام جدول: data |
| `$.data.items` | `anyOf[1]` | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول SubjectItem | GiftCard.docx؛ جدول 12؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1] / anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول SubjectItem | GiftCard.docx؛ جدول 12؛ نام جدول: items |
| `$.data.items[].id` | `anyOf[1] / anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | فهرست اقلام - طبق جدول DesignItem نام در جدول سند: Id؛ نام مصرفی این schema: id. | GiftCard.docx؛ جدول 13؛ نام جدول: Id |
| `$.data.items[].label` | `anyOf[1] / anyOf[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | برچسب نمایشی. نام در جدول سند: Label؛ نام مصرفی این schema: label. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | GiftCard.docx؛ جدول 13؛ نام جدول: Label |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- جدول بعضی کلیدها را با حرف بزرگ و نمونه JSON/قاعده عمومی camelCase با حرف کوچک نوشته است. قرارداد محلی در موارد مشخص شکل camelCase را ترجیح داده است.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [GET] Bank/v2/GiftCards/tags`، جدول پاسخ 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_tags`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_designs"></a>

### API 064 — طرح‌های کارت هدیه

شناسه قرارداد: `get_gift_card_designs`

دریافت لیست طرح های کارت هدیه برای دریافت طرح های کارت هدیه بر اساس موضوع استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/designs` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** tagId از موضوع‌های محلی انتخاب شود؛ شناسه دلخواه بانک در این مجموعه داده وجود ندارد.

**رفتار و اثر بر وضعیت:** برای tagId آزمایشی، فهرست طرح‌های مصنوعی را برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["tagId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.tagId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی موضوع | GiftCard.docx؛ جدول 16؛ نام جدول: tagId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardDesignsDto) | GiftCard.docx؛ جدول 17؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول DesignItem | GiftCard.docx؛ جدول 18؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول DesignItem | GiftCard.docx؛ جدول 18؛ نام جدول: items |
| `$.data.items[].id` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 19؛ نام جدول: id |
| `$.data.items[].imageUrl` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس تصویر | GiftCard.docx؛ جدول 19؛ نام جدول: imageUrl |
| `$.data.items[].isPopular` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | محبوب بودن | GiftCard.docx؛ جدول 19؛ نام جدول: isPopular |
| `$.data.items[].isAvailable` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | در دسترس بودن | GiftCard.docx؛ جدول 19؛ نام جدول: isAvailable |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/designs`، جدول درخواست 16، جدول پاسخ 17
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_designs`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_texts"></a>

### API 065 — متن‌های کارت هدیه

شناسه قرارداد: `get_gift_card_texts`

دریافت لیست متن های کارت هدیه برای دریافت متن های کارت هدیه بر اساس موضوع استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/texts` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** tagId از موضوع‌های محلی انتخاب شود؛ متن‌ها داده مصنوعی هستند.

**رفتار و اثر بر وضعیت:** برای tagId آزمایشی، فهرست متن‌های مصنوعی را برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["tagId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.tagId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی موضوع | GiftCard.docx؛ جدول 22؛ نام جدول: tagId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardTextsDto) | GiftCard.docx؛ جدول 23؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول TextItem | GiftCard.docx؛ جدول 24؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول TextItem | GiftCard.docx؛ جدول 24؛ نام جدول: items |
| `$.data.items[].id` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 25؛ نام جدول: id |
| `$.data.items[].text` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | متن | GiftCard.docx؛ جدول 25؛ نام جدول: text |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/texts`، جدول درخواست 22، جدول پاسخ 23
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_texts`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_packages"></a>

### API 066 — بسته‌بندی‌های کارت هدیه

شناسه قرارداد: `get_gift_card_packages`

دریافت لیست بسته بندی ها برای دریافت لیست بسته بندی ها استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/packages` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. plaintext برابر {} است. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** plaintext ورودی {} است و رمز می‌شود؛ بسته‌بندی و قیمت‌ها مصنوعی‌اند.

**رفتار و اثر بر وضعیت:** بسته‌بندی‌های مصنوعی همراه قیمت نمونه را برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardPackagesDto) | GiftCard.docx؛ جدول 28؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول PackageItemDto | GiftCard.docx؛ جدول 29؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول PackageItemDto | GiftCard.docx؛ جدول 29؛ نام جدول: items |
| `$.data.items[].id` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 30؛ نام جدول: id |
| `$.data.items[].title` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان | GiftCard.docx؛ جدول 30؛ نام جدول: title |
| `$.data.items[].imageUrl` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس تصویر | GiftCard.docx؛ جدول 30؛ نام جدول: imageUrl |
| `$.data.items[].price` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ (ریال) | GiftCard.docx؛ جدول 30؛ نام جدول: price |
| `$.data.items[].gallery` | `anyOf[1]` | `array<string> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 30؛ نام جدول: gallery |
| `$.data.items[].gallery[]` | `anyOf[1] / anyOf[1]` | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 30؛ نام جدول: gallery |
| `$.data.items[].isPopular` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | محبوب بودن | GiftCard.docx؛ جدول 30؛ نام جدول: isPopular |
| `$.data.items[].isAvailable` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | در دسترس بودن | GiftCard.docx؛ جدول 30؛ نام جدول: isAvailable |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/packages`، جدول پاسخ 28
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_packages`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_package_detail"></a>

### API 067 — جزئیات بسته‌بندی کارت هدیه

شناسه قرارداد: `get_gift_card_package_detail`

دریافت جزئیات بسته بندی برای دریافت جزئیات یک بسته بندی استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/packages/detail` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** id از بسته‌بندی محلی باشد؛ داده پیش‌فرض بسته با شناسه 1 دارد.

**رفتار و اثر بر وضعیت:** جزئیات بسته‌بندی مصنوعی با شناسه 1 را می‌خواند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["id"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.id` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه | GiftCard.docx؛ جدول 33؛ نام جدول: id |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول PackageItemDto) | GiftCard.docx؛ جدول 34؛ نام جدول: data |
| `$.data.id` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 33؛ نام جدول: id |
| `$.data.title` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان | GiftCard.docx؛ جدول 35؛ نام جدول: title |
| `$.data.imageUrl` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس تصویر | GiftCard.docx؛ جدول 35؛ نام جدول: imageUrl |
| `$.data.price` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ (ریال) | GiftCard.docx؛ جدول 35؛ نام جدول: price |
| `$.data.gallery` | اصلی | `array<string> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 35؛ نام جدول: gallery |
| `$.data.gallery[]` | `anyOf[1]` | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 35؛ نام جدول: gallery |
| `$.data.isPopular` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | محبوب بودن | GiftCard.docx؛ جدول 35؛ نام جدول: isPopular |
| `$.data.isAvailable` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | در دسترس بودن | GiftCard.docx؛ جدول 35؛ نام جدول: isAvailable |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/packages/detail`، جدول درخواست 33، جدول پاسخ 34
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_package_detail`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_charges"></a>

### API 068 — مبالغ شارژ کارت هدیه

شناسه قرارداد: `get_gift_card_charges`

دریافت لیست مبالغ شارژ کارت هدیه برای دریافت لیست مبالغ شارژ کارت هدیه استفاده می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/charges` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. plaintext برابر {} است. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** plaintext ورودی {} است؛ مقدار شارژ سفارش از مقادیر قابل قبول محلی انتخاب شود.

**رفتار و اثر بر وضعیت:** فهرست مقادیر شارژ مصنوعی کارت هدیه را برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardChargesDto) | GiftCard.docx؛ جدول 38؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول ChargeItem | GiftCard.docx؛ جدول 39؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول ChargeItem | GiftCard.docx؛ جدول 39؛ نام جدول: items |
| `$.data.items[].id` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 40؛ نام جدول: id |
| `$.data.items[].amount` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | GiftCard.docx؛ جدول 40؛ نام جدول: amount |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/charges`، جدول پاسخ 38
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_charges`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-inquiry_gift_card_financial"></a>

### API 069 — استعلام صلاحیت مالی پیش از صدور کارت هدیه

شناسه قرارداد: `inquiry_gift_card_financial`

استعلامات قبل از صدور کارت هدیه FailedInquiryType ==> بدهی معوق بانکی = 4 , چک برگشتی = 3 را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/inquiries/financial` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. plaintext برابر {} است. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** plaintext ورودی {} است؛ صلاحیت مالی پیش‌فرض همیشه مثبت است و سناریو رد بانکی کامل ندارد.

**رفتار و اثر بر وضعیت:** همیشه نتیجه مثبت صلاحیت مالی مصنوعی می‌دهد؛ سناریوی رد اعتبار در این handler مدل نشده است.

**خطاهای محتمل محلی:** در fixture پیش‌فرض شاخه منفی بدهی معوق/چک برگشتی اجرا نمی‌شود؛ خروجی همواره واجدشرایط مصنوعی است. خطاهای مشترک احراز هویت/بدنه همچنان اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول InquiryFinancialDTO) | GiftCard.docx؛ جدول 43؛ نام جدول: data |
| `$.data.isEligible` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 44؛ نام جدول: isEligible |
| `$.data.failedInquiryType` | اصلی | `integer enum [1, 2, 3, 4, 5, 6]` | بله | خیر | enum=[1,2,3,4,5,6] | Enum InquiryType: 1,2,3,4,5,6 | GiftCard.docx؛ جدول 44؛ نام جدول: failedInquiryType |
| `$.data.message` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پیام | GiftCard.docx؛ جدول 43؛ نام جدول: message |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- همیشه isEligible=True؛ سناریوی منفی صلاحیت/اعتبار مدل نشده است.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/inquiries/financial`، جدول پاسخ 43
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_gift_card_financial`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-inquiry_gift_card_postal_code"></a>

### API 070 — استعلام نشانی کد پستی

شناسه قرارداد: `inquiry_gift_card_postal_code`

دریافت اطلاعات پستی با دریافت کد پستی اطلاعات مربوطه ارسال می شود را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/inquiries/postal-code` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** postalCode ده رقم داشته باشد؛ نشانی خروجی نمونه ثابت است، نه استعلام واقعی پست.

**رفتار و اثر بر وضعیت:** ساختار ده‌رقمی کد پستی را بررسی و یک نشانی مصنوعی ثابت برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["postalCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.postalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد پستی | GiftCard.docx؛ جدول 47؛ نام جدول: postalCode |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول InquiryPostalCodeDTO) | GiftCard.docx؛ جدول 48؛ نام جدول: data |
| `$.data.province` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | استان | GiftCard.docx؛ جدول 49؛ نام جدول: province |
| `$.data.city` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شهر | GiftCard.docx؛ جدول 49؛ نام جدول: city |
| `$.data.address` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس | GiftCard.docx؛ جدول 49؛ نام جدول: address |
| `$.data.houseNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پلاک | GiftCard.docx؛ جدول 49؛ نام جدول: houseNumber |
| `$.data.floor` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | طبقه | GiftCard.docx؛ جدول 49؛ نام جدول: floor |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/inquiries/postal-code`، جدول درخواست 47، جدول پاسخ 48
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_gift_card_postal_code`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_user_information"></a>

### API 071 — دریافت اطلاعات کاربر

شناسه قرارداد: `get_gift_card_user_information`

دریافت اطلاعات کاربر را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/user/information` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. plaintext برابر {} است. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** اطلاعات از مالک Bearer استخراج می‌شود؛ plaintext ورودی {} است.

**رفتار و اثر بر وضعیت:** نام، کد ملی و شماره همراه مشتری جاری را برای سفارش هدیه برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول UserInformationDto) | GiftCard.docx؛ جدول 52؛ نام جدول: data |
| `$.data.fullName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام و نام خانوادگی | GiftCard.docx؛ جدول 53؛ نام جدول: fullName |
| `$.data.nationalCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد ملی | GiftCard.docx؛ جدول 53؛ نام جدول: nationalCode |
| `$.data.phoneNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | GiftCard.docx؛ جدول 53؛ نام جدول: phoneNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/user/information`، جدول پاسخ 52
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_user_information`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-update_gift_card_order_preview"></a>

### API 072 — به روزرسانی پیش فاکتور سفارش

شناسه قرارداد: `update_gift_card_order_preview`

اطلاعات پیش‌نویس سفارش کارت هدیه را در قالب orderPreview به‌روز می‌کند؛ مدل درونی بخش‌هایی از ورودی تعریف نشده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `PUT http://192.168.250.199:7060/Bank/v2/GiftCards/order/preview` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** ساختار card/receiver در سند opaque است؛ فقط زیرمجموعه پشتیبانی‌شده محلی پذیرفته می‌شود. null هر بخش آن را حفظ می‌کند؛ سپرده مبدأ باید متعلق به مشتری باشد.

**رفتار و اثر بر وضعیت:** بخش‌های مجاز پیش‌فاکتور محلی را ادغام، مالکیت سپرده و قیمت مصنوعی را بررسی و ذخیره می‌کند؛ null هر بخش به معنی حفظ آن بخش است.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["orderPreview"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.orderPreview` | اصلی | `object` | بله | خیر | additionalProperties=false | پیش‌فاکتور سفارش | GiftCard.docx؛ جدول 56؛ نام جدول: orderPreview |
| `$.orderPreview.card` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | اطلاعات کارت | GiftCard.docx؛ جدول 57؛ نام جدول: card |
| `$.orderPreview.receiver` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | اطلاعات گیرنده | GiftCard.docx؛ جدول 57؛ نام جدول: receiver |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) | GiftCard.docx؛ جدول 58؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- مدل درونی orderPreview.card و receiver در PUT پیش‌فاکتور مشخص نشده و مثال null است؛ نباید مدل خروجی GET را خودکار قرارداد ورودی بدانیم.
- PUT پیش‌فاکتور شناسه درخواست نمی‌گیرد و نمی‌دهد، اما GET آن requestId می‌خواهد. requestId=0 برای پیش‌نویس فعلی یک قرارداد محلی است.
- اجزای opaque مستند تنها به زیرمجموعه‌ای از مدل خروجی تفسیر می‌شوند؛ سایر اشیا 409 می‌گیرند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [PUT] Bank/v2/GiftCards/order/preview`، جدول درخواست 56، جدول پاسخ 58
- قرارداد اجرایی: `contracts/operations.json`، ردیف `update_gift_card_order_preview`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_order_preview"></a>

### API 073 — دریافت پیش فاکتور سفارش

شناسه قرارداد: `get_gift_card_order_preview`

پیش‌فاکتور یک سفارش کارت هدیه را با requestId دریافت می‌کند؛ روش دستیابی به requestId اولیه در سند روشن نیست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/order/preview` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** در این شبیه‌ساز requestId=0 برای پیش‌نویس جاری است؛ این قرارداد محلی را به بانک واقعی تعمیم ندهید.

**رفتار و اثر بر وضعیت:** پیش‌فاکتور سفارش را می‌خواند؛ requestId=0 قرارداد محلی برای پیش‌نویس جاری است و در مستند بانک تأیید نشده است.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | GiftCard.docx؛ جدول 61؛ نام جدول: requestId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardOrderPreviewDto) | GiftCard.docx؛ جدول 62؛ نام جدول: data |
| `$.data.card` | اصلی | `object` | بله | خیر | additionalProperties=false | طبق جدول GiftCardOrderPreviewInfo | GiftCard.docx؛ جدول 63؛ نام جدول: card |
| `$.data.card.totalPayment` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 64؛ نام جدول: totalPayment |
| `$.data.card.cardPropertyId` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نوع کارت | GiftCard.docx؛ جدول 64؛ نام جدول: cardPropertyId |
| `$.data.card.deliveryId` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع تحویل | GiftCard.docx؛ جدول 64؛ نام جدول: deliveryId |
| `$.data.card.deliveryPrice` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | هزینه تحویل | GiftCard.docx؛ جدول 64؛ نام جدول: deliveryPrice |
| `$.data.card.wage` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | کارمزد | GiftCard.docx؛ جدول 64؛ نام جدول: wage |
| `$.data.card.sourceDepositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | GiftCard.docx؛ جدول 64؛ نام جدول: sourceDepositNumber |
| `$.data.card.pan` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره کارت | GiftCard.docx؛ جدول 64؛ نام جدول: pan |
| `$.data.card.amount` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مبلغ (ریال) | GiftCard.docx؛ جدول 64؛ نام جدول: amount |
| `$.data.card.packagingPrice` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | هزینه بسته بندی | GiftCard.docx؛ جدول 64؛ نام جدول: packagingPrice |
| `$.data.card.packagingType` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نوع بسته بندی به صورت متنی | GiftCard.docx؛ جدول 64؛ نام جدول: packagingType |
| `$.data.card.packagingId` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع بسته بندی | GiftCard.docx؛ جدول 64؛ نام جدول: packagingId |
| `$.data.card.designId` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع طراحی | GiftCard.docx؛ جدول 64؛ نام جدول: designId |
| `$.data.card.designUrl` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس طراحی | GiftCard.docx؛ جدول 64؛ نام جدول: designUrl |
| `$.data.card.textId` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع متن | GiftCard.docx؛ جدول 64؛ نام جدول: textId |
| `$.data.card.text` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | متن | GiftCard.docx؛ جدول 64؛ نام جدول: text |
| `$.data.card.previewWageAmount` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مقدار کارمزد | GiftCard.docx؛ جدول 64؛ نام جدول: previewWageAmount |
| `$.data.card.tax` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مالیات | GiftCard.docx؛ جدول 64؛ نام جدول: tax |
| `$.data.receiver` | اصلی | `object` | بله | خیر | additionalProperties=false | اطلاعات گیرنده - طبق جدول GiftCardOrderPreviewReceiver | GiftCard.docx؛ جدول 63؛ نام جدول: receiver |
| `$.data.receiver.deliveryDate` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | تاریخ تحویل | GiftCard.docx؛ جدول 65؛ نام جدول: deliveryDate |
| `$.data.receiver.donated` | اصلی | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | اهدا شده | GiftCard.docx؛ جدول 65؛ نام جدول: donated |
| `$.data.receiver.fullName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام و نام خانوادگی | GiftCard.docx؛ جدول 65؛ نام جدول: fullName |
| `$.data.receiver.phoneNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | GiftCard.docx؛ جدول 65؛ نام جدول: phoneNumber |
| `$.data.receiver.nationalCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد ملی | GiftCard.docx؛ جدول 65؛ نام جدول: nationalCode |
| `$.data.receiver.postalCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد پستی | GiftCard.docx؛ جدول 65؛ نام جدول: postalCode |
| `$.data.receiver.province` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | استان | GiftCard.docx؛ جدول 65؛ نام جدول: province |
| `$.data.receiver.city` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شهر | GiftCard.docx؛ جدول 65؛ نام جدول: city |
| `$.data.receiver.address` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس | GiftCard.docx؛ جدول 65؛ نام جدول: address |
| `$.data.receiver.houseNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پلاک | GiftCard.docx؛ جدول 65؛ نام جدول: houseNumber |
| `$.data.receiver.floor` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | طبقه | GiftCard.docx؛ جدول 65؛ نام جدول: floor |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- PUT پیش‌فاکتور شناسه درخواست نمی‌گیرد و نمی‌دهد، اما GET آن requestId می‌خواهد. requestId=0 برای پیش‌نویس فعلی یک قرارداد محلی است.
- زنجیره شناسه پیش‌نویس مبهم؛ شناسه 0 قرارداد اختصاصی شبیه‌ساز است.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/order/preview`، جدول درخواست 61، جدول پاسخ 62
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_order_preview`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-issue_gift_card"></a>

### API 074 — صدور اولیه کارت هدیه و ایجاد رمز پرداخت

شناسه قرارداد: `issue_gift_card`

درخواست صدور کارت هدیه و ارسال OTP مربوط را با اطلاعات کارت و گیرنده ثبت می‌کند و مرجع درخواست/پیگیری می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/card/issue` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** سپرده مبدأ، طرح/بسته/متن/مبلغ معتبر و گیرنده موجود در fixture لازم‌اند؛ اطلاعات سفارش با پیش‌فاکتور محلی سازگار باشد.

**رفتار و اثر بر وضعیت:** مشخصات سفارش، مالکیت مبدأ، قیمت و گیرنده مصنوعی را بررسی، سفارش در انتظار پرداخت و رمز پرداخت ایجاد می‌کند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["cardInformation", "receiver"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.cardInformation` | اصلی | `object` | بله | خیر | additionalProperties=false | طبق جدول GiftCardInformation | GiftCard.docx؛ جدول 68؛ نام جدول: cardInformation |
| `$.cardInformation.requestId` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | شماره درخواست | GiftCard.docx؛ جدول 69؛ نام جدول: requestId |
| `$.cardInformation.cardPropertyId` | اصلی | `integer \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | نوع کارت | GiftCard.docx؛ جدول 69؛ نام جدول: cardPropertyId |
| `$.cardInformation.sourceDepositNumber` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | GiftCard.docx؛ جدول 69؛ نام جدول: sourceDepositNumber |
| `$.cardInformation.pan` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | شماره کارت | GiftCard.docx؛ جدول 69؛ نام جدول: pan |
| `$.cardInformation.amount` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مبلغ (ریال) | GiftCard.docx؛ جدول 69؛ نام جدول: amount |
| `$.cardInformation.packagingId` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع بسته بندی | GiftCard.docx؛ جدول 69؛ نام جدول: packagingId |
| `$.cardInformation.designId` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع طراحی | GiftCard.docx؛ جدول 69؛ نام جدول: designId |
| `$.cardInformation.textId` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | نوع متن | GiftCard.docx؛ جدول 69؛ نام جدول: textId |
| `$.receiver` | اصلی | `object` | بله | خیر | additionalProperties=false | اطلاعات گیرنده - طبق جدول GiftCardReceiver | GiftCard.docx؛ جدول 68؛ نام جدول: receiver |
| `$.receiver.deliveryDate` | اصلی | `integer \| null` | خیر | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | تاریخ تحویل | GiftCard.docx؛ جدول 70؛ نام جدول: deliveryDate |
| `$.receiver.donated` | اصلی | `boolean \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | اهدا شده | GiftCard.docx؛ جدول 70؛ نام جدول: donated |
| `$.receiver.fullName` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | نام و نام خانوادگی | GiftCard.docx؛ جدول 70؛ نام جدول: fullName |
| `$.receiver.phoneNumber` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | GiftCard.docx؛ جدول 70؛ نام جدول: phoneNumber |
| `$.receiver.nationalCode` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | کد ملی | GiftCard.docx؛ جدول 70؛ نام جدول: nationalCode |
| `$.receiver.postalCode` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | کد پستی | GiftCard.docx؛ جدول 70؛ نام جدول: postalCode |
| `$.receiver.province` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | استان | GiftCard.docx؛ جدول 70؛ نام جدول: province |
| `$.receiver.city` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | شهر | GiftCard.docx؛ جدول 70؛ نام جدول: city |
| `$.receiver.address` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | آدرس | GiftCard.docx؛ جدول 70؛ نام جدول: address |
| `$.receiver.houseNumber` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | پلاک | GiftCard.docx؛ جدول 70؛ نام جدول: houseNumber |
| `$.receiver.floor` | اصلی | `string \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | طبقه | GiftCard.docx؛ جدول 70؛ نام جدول: floor |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول GiftCardIssuanceDTO) | GiftCard.docx؛ جدول 71؛ نام جدول: data |
| `$.data.requestId` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | شناسه‌ی درخواست | GiftCard.docx؛ جدول 69؛ نام جدول: requestId |
| `$.data.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | GiftCard.docx؛ جدول 72؛ نام جدول: tracker |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- جدول صدور کارت هدیه cardInformation و receiver دارد، اما نمونه ورودی شبیه پاسخ است و cardTypeId اضافه دارد. پیاده‌سازی از جدول پیروی می‌کند؛ نمونه سند باید اصلاح شود.
- متن صدور/تأیید پرداخت کارت هدیه موفقیت را status=1 و نمونه statusCode=200 می‌نامد. شبیه‌ساز مقدار ۲۰۰ نمونه را برمی‌گرداند.
- صدور کارت هدیه requestId/tracker برمی‌گرداند، اما تأیید پرداخت علاوه بر آن id می‌خواهد. رابطه این شناسه‌ها در سند روشن نیست؛ دریافت id از فهرست/جزئیات سیاست محلی است.
- receiver فقط مشتریان fixture؛ شناسه‌های طرح/بسته و هزینه‌ها محلی و محدودند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/card/issue`، جدول درخواست 68، جدول پاسخ 71
- قرارداد اجرایی: `contracts/operations.json`، ردیف `issue_gift_card`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-verify_gift_card_payment_otp"></a>

### API 075 — تأیید رمز و پرداخت کارت هدیه

شناسه قرارداد: `verify_gift_card_payment_otp`

OTP پرداخت کارت هدیه را به همراه شناسه‌های درخواست تأیید می‌کند تا مرحله کسر کارمزد تکمیل شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/payments/otp/verify` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** requestId، id، tracker و OTP متعلق به یک سفارش قابل پرداخت باشند؛ مانده مبدأ مبلغ سفارش را پوشش دهد. id را از فهرست/جزئیات محلی بردارید.

**رفتار و اثر بر وضعیت:** شناسه‌ها و رمز را بررسی، یک‌بار مبلغ سفارش را برداشت و شماره کارت هدیه و وضعیت پرداخت مصنوعی ثبت می‌کند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId", "id", "tracker", "otp"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | GiftCard.docx؛ جدول 75؛ نام جدول: requestId |
| `$.id` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه | GiftCard.docx؛ جدول 75؛ نام جدول: id |
| `$.tracker` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد رهگیری | GiftCard.docx؛ جدول 75؛ نام جدول: tracker |
| `$.otp` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | رمز یکبار مصرف | GiftCard.docx؛ جدول 75؛ نام جدول: otp |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول GiftCardVerifyPaymentOtpDTO) | GiftCard.docx؛ جدول 76؛ نام جدول: data |
| `$.data.pan` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره کارت | GiftCard.docx؛ جدول 77؛ نام جدول: pan |
| `$.data.maxDeliveryDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 77؛ نام جدول: maxDeliveryDate |
| `$.data.fullAddress` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | GiftCard.docx؛ جدول 77؛ نام جدول: fullAddress |
| `$.data.currentStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | Enum EGiftCardDtoStatus: 0,1,2,3,4,5 | GiftCard.docx؛ جدول 77؛ نام جدول: currentStatus |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- متن صدور/تأیید پرداخت کارت هدیه موفقیت را status=1 و نمونه statusCode=200 می‌نامد. شبیه‌ساز مقدار ۲۰۰ نمونه را برمی‌گرداند.
- صدور کارت هدیه requestId/tracker برمی‌گرداند، اما تأیید پرداخت علاوه بر آن id می‌خواهد. رابطه این شناسه‌ها در سند روشن نیست؛ دریافت id از فهرست/جزئیات سیاست محلی است.
- id برای تأیید از لیست/جزئیات محلی به دست می‌آید؛ رابطه بانک با requestId مستند نشده است.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/payments/otp/verify`، جدول درخواست 75، جدول پاسخ 76
- قرارداد اجرایی: `contracts/operations.json`، ردیف `verify_gift_card_payment_otp`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_cards"></a>

### API 076 — فهرست کارت‌های هدیه

شناسه قرارداد: `get_gift_cards`

فهرست کارت‌های هدیه مرتبط با مشتری را با فیلترها و وضعیت صدور/پرداخت دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** step، donated و صفحه‌بندی براساس جدول باشند؛ فقط سفارش‌های قابل دسترس مشتری نمایش داده می‌شوند.

**رفتار و اثر بر وضعیت:** سفارش‌های هدیه قابل دسترس مشتری را با فیلتر step/donated و صفحه‌بندی برمی‌گرداند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["step", "donated", "pageSize", "pageNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.step` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مرحله | GiftCard.docx؛ جدول 80؛ نام جدول: step |
| `$.donated` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | اهدا شده | GiftCard.docx؛ جدول 80؛ نام جدول: donated |
| `$.pageSize` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد در هر صفحه | GiftCard.docx؛ جدول 80؛ نام جدول: pageSize |
| `$.pageNumber` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره صفحه | GiftCard.docx؛ جدول 80؛ نام جدول: pageNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardsDto) | GiftCard.docx؛ جدول 81؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول GiftCardItem | GiftCard.docx؛ جدول 82؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول GiftCardItem | GiftCard.docx؛ جدول 82؛ نام جدول: items |
| `$.data.items[].requestId` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی درخواست | GiftCard.docx؛ جدول 83؛ نام جدول: requestId |
| `$.data.items[].id` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 83؛ نام جدول: id |
| `$.data.items[].amount` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ (ریال) | GiftCard.docx؛ جدول 83؛ نام جدول: amount |
| `$.data.items[].wage` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | کارمزد | GiftCard.docx؛ جدول 83؛ نام جدول: wage |
| `$.data.items[].cardType` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نوع کارت | GiftCard.docx؛ جدول 83؛ نام جدول: cardType |
| `$.data.items[].pan` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره کارت | GiftCard.docx؛ جدول 83؛ نام جدول: pan |
| `$.data.items[].date` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ | GiftCard.docx؛ جدول 83؛ نام جدول: date |
| `$.data.items[].actionDescription` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توصیف اکشن | GiftCard.docx؛ جدول 83؛ نام جدول: actionDescription |
| `$.data.items[].status` | `anyOf[1]` | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت - Enum EGiftCardDtoStatus: 0,1,2,3,4,5 | GiftCard.docx؛ جدول 83؛ نام جدول: status |
| `$.data.items[].statusDescription` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توصیف وضعیت | GiftCard.docx؛ جدول 83؛ نام جدول: statusDescription |
| `$.data.items[].tracker` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | GiftCard.docx؛ جدول 83؛ نام جدول: tracker |
| `$.data.totalCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل | GiftCard.docx؛ جدول 82؛ نام جدول: totalCount |
| `$.data.pageSize` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد در هر صفحه | GiftCard.docx؛ جدول 80؛ نام جدول: pageSize |
| `$.data.pageNumber` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره صفحه | GiftCard.docx؛ جدول 80؛ نام جدول: pageNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards`، جدول درخواست 80، جدول پاسخ 81
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_cards`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="op-get_gift_card_detail"></a>

### API 077 — جزئیات کارت هدیه

شناسه قرارداد: `get_gift_card_detail`

اطلاعات و وضعیت یک کارت هدیه مشخص را برای نمایش جزئیات یا ادامه پرداخت بازیابی می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/GiftCards/detail` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** requestId و id با سفارش یکسان و مجاز تطبیق داشته باشند؛ اطلاعات مبدأ برای گیرنده دیگر محدود می‌شود.

**رفتار و اثر بر وضعیت:** جزئیات سفارش مجاز را می‌خواند و سپرده مبدأ را از نمایش برای گیرنده دیگر حذف می‌کند.

**خطاهای محتمل محلی:** شناسه طرح/بسته/سفارش نامعتبر، مدل opaque پشتیبانی‌نشده، گیرنده ناشناخته، عدم مالکیت، مبلغ یا کد پستی نامعتبر، مانده ناکافی یا OTP/ردیف سفارش نامنطبق؛ فقط شرایط مرتبط با همان مرحله اعمال می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId", "id"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | GiftCard.docx؛ جدول 86؛ نام جدول: requestId |
| `$.id` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه | GiftCard.docx؛ جدول 86؛ نام جدول: id |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول RetrieveGiftCardByIdDto) | GiftCard.docx؛ جدول 87؛ نام جدول: data |
| `$.data.card` | اصلی | `object` | بله | خیر | additionalProperties=false | طبق جدول GiftCardInfoDto | GiftCard.docx؛ جدول 88؛ نام جدول: card |
| `$.data.card.requestId` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه‌ی درخواست | GiftCard.docx؛ جدول 86؛ نام جدول: requestId |
| `$.data.card.id` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شناسه | GiftCard.docx؛ جدول 86؛ نام جدول: id |
| `$.data.card.status` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت - Enum EGiftCardDtoStatus: 0,1,2,3,4,5 | GiftCard.docx؛ جدول 89؛ نام جدول: status |
| `$.data.card.statusDescription` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توصیف وضعیت | GiftCard.docx؛ جدول 89؛ نام جدول: statusDescription |
| `$.data.card.pan` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره کارت | GiftCard.docx؛ جدول 89؛ نام جدول: pan |
| `$.data.card.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ (ریال) | GiftCard.docx؛ جدول 89؛ نام جدول: amount |
| `$.data.card.wage` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | کارمزد | GiftCard.docx؛ جدول 89؛ نام جدول: wage |
| `$.data.card.tax` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مالیات | GiftCard.docx؛ جدول 89؛ نام جدول: tax |
| `$.data.card.packagingPrice` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | هزینه بسته بندی | GiftCard.docx؛ جدول 89؛ نام جدول: packagingPrice |
| `$.data.card.packagingType` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نوع بسته بندی به صورت متن | GiftCard.docx؛ جدول 89؛ نام جدول: packagingType |
| `$.data.card.deliveryPrice` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | هزینه تحویل | GiftCard.docx؛ جدول 89؛ نام جدول: deliveryPrice |
| `$.data.card.totalPayment` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | کل پرداختی | GiftCard.docx؛ جدول 89؛ نام جدول: totalPayment |
| `$.data.card.cardText` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | متن کارت | GiftCard.docx؛ جدول 89؛ نام جدول: cardText |
| `$.data.card.designUrl` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس طرح | GiftCard.docx؛ جدول 89؛ نام جدول: designUrl |
| `$.data.card.sourceDepositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده‌ی مبدا | GiftCard.docx؛ جدول 89؛ نام جدول: sourceDepositNumber |
| `$.data.card.tracker` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد رهگیری | GiftCard.docx؛ جدول 89؛ نام جدول: tracker |
| `$.data.receiver` | اصلی | `object` | بله | خیر | additionalProperties=false | اطلاعات گیرنده - طبق جدول GiftCardReceiverDto | GiftCard.docx؛ جدول 88؛ نام جدول: receiver |
| `$.data.receiver.fullName` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام و نام خانوادگی | GiftCard.docx؛ جدول 90؛ نام جدول: fullName |
| `$.data.receiver.phoneNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره تلفن همراه | GiftCard.docx؛ جدول 90؛ نام جدول: phoneNumber |
| `$.data.receiver.fullAddress` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آدرس کامل | GiftCard.docx؛ جدول 90؛ نام جدول: fullAddress |
| `$.data.receiver.postalCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد پستی | GiftCard.docx؛ جدول 90؛ نام جدول: postalCode |
| `$.data.receiver.deliveryDate` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | تاریخ تحویل | GiftCard.docx؛ جدول 90؛ نام جدول: deliveryDate |
| `$.data.warningMessage` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | متن هشدار | GiftCard.docx؛ جدول 88؛ نام جدول: warningMessage |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S11](#source-s11) `GiftCard.docx`، بخش `API name: [POST] Bank/v2/GiftCards/detail`، جدول درخواست 86، جدول پاسخ 87
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_gift_card_detail`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/gift.py`، تابع `dispatch`.

---

<a id="group-cheques"></a>

## ۸. چک صیادی، صدور، پذیرش، انتقال و عودت

شماره دسته‌چک و شناسه صیادی را از فهرست متعلق به مشتری بگیرید. جریان صدور محلی: استعلام/ثبت اولیه ← ویرایش پیش‌نویس ← دریافت پیش‌نویس برای بازبینی ← ثبت نهایی. در پذیرش، انتقال یا عودت، استعلام متناسب با نقش مشتری باید برای نسخه جاری چک انجام شود. برخی خواندن‌ها مانند دریافت پیش‌نویس صدور، علامت بازبینی در وضعیت محلی ثبت می‌کنند.

انتقال چک تنها با `requestId` زمینه ازپیش‌تعریف‌شده آزمایشی قابل نمایش است؛ سند API ایجاد زمینه و تعیین گیرنده انتقال را ارائه نکرده است. یادآور فقط تنظیم ذخیره می‌کند. چک‌ها و اشخاص این بسته مصنوعی‌اند و هیچ ثبت واقعی در سامانه صیاد انجام نمی‌شود.

<a id="op-get_cheque_menu"></a>

### API 078 — فهرست منوهای چک

شناسه قرارداد: `get_cheque_menu`

لیست منوهای چک Type ==> ChequeBookList = 1 , ChequeIssue = 2 , ChequeTransfer = 3 , ChequeAcceptOrReject = 4 , ChequeGiveBack = 5 , ChequeInquiry = 6 را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/MenuCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** depositNumber متعلق به مشتری باشد.

**رفتار و اثر بر وضعیت:** مالکیت سپرده را بررسی و منوی ثابت شش‌گانه خدمات چک برمی‌گرداند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["depositNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 8؛ نام جدول: depositNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeMenuResponse) | Cheque-Service-Reference.docx؛ جدول 9؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول ChequeMenuDto | Cheque-Service-Reference.docx؛ جدول 10؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول ChequeMenuDto | Cheque-Service-Reference.docx؛ جدول 10؛ نام جدول: items |
| `$.data.items[].title` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان | Cheque-Service-Reference.docx؛ جدول 11؛ نام جدول: title |
| `$.data.items[].icon` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | آیکون | Cheque-Service-Reference.docx؛ جدول 11؛ نام جدول: icon |
| `$.data.items[].type` | `anyOf[1]` | `integer enum [1, 2, 3, 4, 5, 6]` | بله | خیر | enum=[1,2,3,4,5,6] | نوع - Enum ChequeMenuEnum: 1 = ChequeBookList (لیست دسته‌چک‌ها)، 2 = ChequeIssue (صدور چک)، 3 = ChequeTransfer (انتقال چک)، 4 = ChequeAcceptOrReject (تایید یا رد چک)، 5 = ChequeGiveBack (عودت چک)، 6 = ChequeInquiry (استعلام چک) | Cheque-Service-Reference.docx؛ جدول 11؛ نام جدول: type |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/MenuCheque`، جدول درخواست 8، جدول پاسخ 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_cheque_menu`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_cheque_book_list"></a>

### API 079 — لیست دسته چک ها

شناسه قرارداد: `inquiry_cheque_book_list`

لیست دسته چک ها را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InqueryChequeBookList` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** depositNumber متعلق به مشتری و دارای دسته‌چک آزمایشی باشد.

**رفتار و اثر بر وضعیت:** دسته‌چک‌های مصنوعی سپرده مشتری و تعداد برگ‌های بلااستفاده/ردشده را محاسبه می‌کند؛ سایر شمارش‌های بانکی صفر هستند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["depositNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 15؛ نام جدول: depositNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeBookListResponse) | Cheque-Service-Reference.docx؛ جدول 16؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول ChequeBookListItem | Cheque-Service-Reference.docx؛ جدول 17؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول ChequeBookListItem | Cheque-Service-Reference.docx؛ جدول 17؛ نام جدول: items |
| `$.data.items[].depositNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 15؛ نام جدول: depositNumber |
| `$.data.items[].issueDate` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ صدور دسته‌چک (Timestamp) | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: issueDate |
| `$.data.items[].number` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | شماره | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: number |
| `$.data.items[].numberOfPartialCashCheque` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد چک‌های نقد جزئی | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: numberOfPartialCashCheque |
| `$.data.items[].numberOfPassCheque` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد چک‌های پاس‌شده | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: numberOfPassCheque |
| `$.data.items[].numberOfPermanentBlockedCheque` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد چک‌های مسدود دائم | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: numberOfPermanentBlockedCheque |
| `$.data.items[].numberOfRejectCheque` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد چک‌های برگشتی | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: numberOfRejectCheque |
| `$.data.items[].numberOfTemporaryBlockCheque` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد چک‌های مسدود موقت | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: numberOfTemporaryBlockCheque |
| `$.data.items[].numberOfUnusedCheque` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد چک‌های استفاده‌نشده | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: numberOfUnusedCheque |
| `$.data.items[].pageCount` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تعداد برگ‌ها | Cheque-Service-Reference.docx؛ جدول 18؛ نام جدول: pageCount |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/InqueryChequeBookList`، جدول درخواست 15، جدول پاسخ 16
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_cheque_book_list`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_cheque"></a>

### API 080 — لیست برگ چک ها

شناسه قرارداد: `inquiry_cheque`

لیست برگ چک ها را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InqueryCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** depositNumber و chequeBookNumber باید متعلق به مشتری و یکدیگر باشند.

**رفتار و اثر بر وضعیت:** برگ‌های دسته‌چک مشتری و وضعیت، مبلغ و تنظیم یادآورشان را برمی‌گرداند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["depositNumber", "chequeBookNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 22؛ نام جدول: depositNumber |
| `$.chequeBookNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره دسته‌چک | Cheque-Service-Reference.docx؛ جدول 22؛ نام جدول: chequeBookNumber |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInqueryResponse) | Cheque-Service-Reference.docx؛ جدول 23؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول ChequeInqueryItem | Cheque-Service-Reference.docx؛ جدول 24؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول ChequeInqueryItem | Cheque-Service-Reference.docx؛ جدول 24؛ نام جدول: items |
| `$.data.items[].depositNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 22؛ نام جدول: depositNumber |
| `$.data.items[].registerChequeDate` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ ثبت چک (Timestamp) | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: registerChequeDate |
| `$.data.items[].number` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: number |
| `$.data.items[].status` | `anyOf[1]` | `integer enum [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]` | بله | خیر | enum=[0,1,2,3,4,5,6,7,8,9] | وضعیت - Enum ChequeStatus: | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: status |
| `$.data.items[].statusTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی status | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: statusTitle |
| `$.data.items[].description` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: description |
| `$.data.items[].balance` | `anyOf[1]` | `number \| null` | بله | بله | در schema قید بیشتری ثبت نشده | مانده | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: balance |
| `$.data.items[].changeStatusDate` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ تغییر وضعیت (Timestamp) | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: changeStatusDate |
| `$.data.items[].sayadId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: sayadId |
| `$.data.items[].seriesNumber` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سری | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: seriesNumber |
| `$.data.items[].reminder` | `anyOf[1]` | `object` | بله | خیر | additionalProperties=false | یادآور - طبق جدول ChequeInqueryReminder | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: reminder |
| `$.data.items[].reminder.reminderAt` | `anyOf[1]` | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | زمان یادآوری (Timestamp) | Cheque-Service-Reference.docx؛ جدول 26؛ نام جدول: reminderAt |
| `$.data.items[].reminder.description` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 25؛ نام جدول: description |
| `$.data.items[].reminder.canReminder` | `anyOf[1]` | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | امکان ثبت یادآور | Cheque-Service-Reference.docx؛ جدول 26؛ نام جدول: canReminder |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- فاصله‌های داخل مسیر چاپی حذف شده‌اند؛ بزرگی و کوچکی حروف مسیر حفظ شده و فقط aliasهای صریح ثبت شده‌اند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank /v2/Cheque/InqueryCheque`، جدول درخواست 22، جدول پاسخ 23
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_sayad_cheque_by_issuer"></a>

### API 081 — استعلام چک با شناسه صیادی برای ثبت کننده

شناسه قرارداد: `inquiry_sayad_cheque_by_issuer`

استعلام چک با شناسه صیادی برای ثبت کننده را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Cheque/InquirySayadChequeByIssuer` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByIssuer` | Cheque-Service-Reference.docx: endpoint summary table |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** sayadId متعلق به صادرکننده فعلی باشد؛ استعلام نسخه جاری چک در نشست ثبت می‌شود.

**رفتار و اثر بر وضعیت:** مالکیت صادرکننده را بررسی، نسخه چک را برای استعلام علامت‌گذاری و نمای اطلاعات صادرکننده می‌دهد.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 30؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInquerySayadByIssuerResponse) | Cheque-Service-Reference.docx؛ جدول 31؛ نام جدول: data |
| `$.data.receivers` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | گیرندگان - طبق جدول ChequeInquerySayadByIssuerReceiver | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: receivers |
| `$.data.receivers[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | گیرندگان - طبق جدول ChequeInquerySayadByIssuerReceiver | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: receivers |
| `$.data.receivers[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام نام در جدول سند: Name؛ نام مصرفی این schema: name. | Cheque-Service-Reference.docx؛ جدول 33؛ نام جدول: Name |
| `$.data.receivers[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 33؛ نام جدول: nationalId |
| `$.data.receivers[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType | Cheque-Service-Reference.docx؛ جدول 33؛ نام جدول: personalityType |
| `$.data.receivers[].personalityTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی personalityType | Cheque-Service-Reference.docx؛ جدول 33؛ نام جدول: personalityTypeTitle |
| `$.data.receivers[].pervasiveId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی فراگیر | Cheque-Service-Reference.docx؛ جدول 33؛ نام جدول: pervasiveId |
| `$.data.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: amount |
| `$.data.bankCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد بانک | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: bankCode |
| `$.data.bankTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام بانک | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: bankTitle |
| `$.data.blockStatus` | اصلی | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت مسدودی - Enum SayadChequeBlockStatusWS | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: blockStatus |
| `$.data.blockStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی blockStatus | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: blockStatusTitle |
| `$.data.branchCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد شعبه | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: branchCode |
| `$.data.chequeMedia` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | نوع رسانه‌ی چک (کاغذی/دیجیتال) - Enum SayadChequeMediaWS: 0,1 | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: chequeMedia |
| `$.data.chequeMediaTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeMedia | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: chequeMediaTitle |
| `$.data.chequeStatus` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | وضعیت چک - Enum SayadChequeStatusWS | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: chequeStatus |
| `$.data.chequeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeStatus | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: chequeStatusTitle |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: description |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: dueDate |
| `$.data.guaranteeStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت ضمانت - Enum SayadChequeGuaranteeStatusWS | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: guaranteeStatus |
| `$.data.guaranteeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی guaranteeStatus | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: guaranteeStatusTitle |
| `$.data.locked` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | وضعیت قفل - Enum SayadChequeLockStatusWS | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: locked |
| `$.data.lockedTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی locked | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: lockedTitle |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: reasonCodeTitle |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 30؛ نام جدول: sayadId |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 32؛ نام جدول: serialNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- جدول بعضی کلیدها را با حرف بزرگ و نمونه JSON/قاعده عمومی camelCase با حرف کوچک نوشته است. قرارداد محلی در موارد مشخص شکل camelCase را ترجیح داده است.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- فاصله‌های داخل مسیر چاپی حذف شده‌اند؛ بزرگی و کوچکی حروف مسیر حفظ شده و فقط aliasهای صریح ثبت شده‌اند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] Bank/v2/Cheque/InquirySayadChequeByIssuer`، جدول درخواست 30، جدول پاسخ 31
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_sayad_cheque_by_issuer`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_sayad_cheque_by_issuer_with_holder"></a>

### API 082 — استعلام چک با شناسه صیادی برای ثبت کننده به همراه چک کردن مالک

شناسه قرارداد: `inquiry_sayad_cheque_by_issuer_with_holder`

استعلام چک با شناسه صیادی برای ثبت کننده به همراه چک کردن مالک را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByIssuerWithHolder` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مشتری باید نقش صادرکننده مجاز داشته باشد؛ نتیجه شامل دارندگان نمونه است.

**رفتار و اثر بر وضعیت:** مالکیت صادرکننده را بررسی و اطلاعات چک همراه دارندگان مصنوعی را برمی‌گرداند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 37؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInquerySayadByIssuerHolderResponse) | Cheque-Service-Reference.docx؛ جدول 38؛ نام جدول: data |
| `$.data.receivers` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | گیرندگان - طبق جدول ChequeInquerySayadByIssuerHolderReceiver | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: receivers |
| `$.data.receivers[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | گیرندگان - طبق جدول ChequeInquerySayadByIssuerHolderReceiver | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: receivers |
| `$.data.receivers[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 40؛ نام جدول: name |
| `$.data.receivers[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 40؛ نام جدول: nationalId |
| `$.data.receivers[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType | Cheque-Service-Reference.docx؛ جدول 40؛ نام جدول: personalityType |
| `$.data.receivers[].personalityTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی personalityType | Cheque-Service-Reference.docx؛ جدول 40؛ نام جدول: personalityTypeTitle |
| `$.data.receivers[].pervasiveId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی فراگیر | Cheque-Service-Reference.docx؛ جدول 40؛ نام جدول: pervasiveId |
| `$.data.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: amount |
| `$.data.bankCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد بانک | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: bankCode |
| `$.data.bankTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام بانک | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: bankTitle |
| `$.data.blockStatus` | اصلی | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت مسدودی - Enum SayadChequeBlockStatusWS: | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: blockStatus |
| `$.data.blockStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی blockStatus | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: blockStatusTitle |
| `$.data.branchCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد شعبه | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: branchCode |
| `$.data.chequeMedia` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | نوع رسانه‌ی چک (کاغذی/دیجیتال) - Enum SayadChequeMediaWS | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: chequeMedia |
| `$.data.chequeMediaTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeMedia | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: chequeMediaTitle |
| `$.data.chequeStatus` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | وضعیت چک - Enum SayadChequeStatusWS: | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: chequeStatus |
| `$.data.chequeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeStatus | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: chequeStatusTitle |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: description |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: dueDate |
| `$.data.guaranteeStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت ضمانت - Enum SayadChequeGuaranteeStatusWS: | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: guaranteeStatus |
| `$.data.guaranteeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی guaranteeStatus | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: guaranteeStatusTitle |
| `$.data.locked` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | وضعیت قفل - Enum SayadChequeLockStatusWS | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: locked |
| `$.data.lockedTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی locked | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: lockedTitle |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: reasonCodeTitle |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 37؛ نام جدول: sayadId |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 39؛ نام جدول: serialNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/InquirySayadChequeByIssuerWithHolder`، جدول درخواست 37، جدول پاسخ 38
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_sayad_cheque_by_issuer_with_holder`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_sayad_cheque_by_holder"></a>

### API 083 — استعلام چک با شناسه صیادی برای مالک

شناسه قرارداد: `inquiry_sayad_cheque_by_holder`

استعلام چک با شناسه صیادی برای مالک را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByHolder` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مشتری دارنده یا گیرنده مجاز همان چک باشد؛ این استعلام پیش‌نیاز محلی پذیرش/رد است.

**رفتار و اثر بر وضعیت:** صلاحیت دارنده/گیرنده را بررسی و استعلام لازم برای پذیرش یا رد همان نسخه چک را ثبت می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 44؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInquerySayadByHolderResponse) | Cheque-Service-Reference.docx؛ جدول 45؛ نام جدول: data |
| `$.data.allowedAcceptActionType` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | عملیات مجاز - Enum SayadChequeAllowedAcceptActionTypeWS: 0,1 | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: allowedAcceptActionType |
| `$.data.allowedAcceptActionTypeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی allowedAcceptActionType | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: allowedAcceptActionTypeTitle |
| `$.data.holders` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | دارندگان - طبق جدول ChequeInquerySayadByHolderHolders | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: holders |
| `$.data.holders[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | دارندگان - طبق جدول ChequeInquerySayadByHolderHolders | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: holders |
| `$.data.holders[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 47؛ نام جدول: name |
| `$.data.holders[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 47؛ نام جدول: nationalId |
| `$.data.holders[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType | Cheque-Service-Reference.docx؛ جدول 47؛ نام جدول: personalityType |
| `$.data.holders[].personalityTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی personalityType | Cheque-Service-Reference.docx؛ جدول 47؛ نام جدول: personalityTypeTitle |
| `$.data.holders[].pervasiveId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی فراگیر | Cheque-Service-Reference.docx؛ جدول 47؛ نام جدول: pervasiveId |
| `$.data.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: amount |
| `$.data.bankCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد بانک | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: bankCode |
| `$.data.bankTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام بانک | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: bankTitle |
| `$.data.blockStatus` | اصلی | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت مسدودی - Enum SayadChequeBlockStatusWS: 0,1,2,3 | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: blockStatus |
| `$.data.blockStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی blockStatus | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: blockStatusTitle |
| `$.data.branchCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد شعبه | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: branchCode |
| `$.data.chequeMedia` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | نوع رسانه‌ی چک (کاغذی/دیجیتال) - Enum SayadChequeMediaWS | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: chequeMedia |
| `$.data.chequeMediaTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeMedia | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: chequeMediaTitle |
| `$.data.chequeStatus` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | وضعیت چک - Enum SayadChequeStatusWS: | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: chequeStatus |
| `$.data.chequeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeStatus | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: chequeStatusTitle |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: description |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: dueDate |
| `$.data.guaranteeStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت ضمانت - Enum SayadChequeGuaranteeStatusWS | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: guaranteeStatus |
| `$.data.guaranteeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی guaranteeStatus | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: guaranteeStatusTitle |
| `$.data.locked` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | وضعیت قفل - Enum SayadChequeLockStatusWS: | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: locked |
| `$.data.lockedTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی locked | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: lockedTitle |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: reasonCodeTitle |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 44؛ نام جدول: sayadId |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 46؛ نام جدول: serialNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/InquirySayadChequeByHolder`، جدول درخواست 44، جدول پاسخ 45
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_sayad_cheque_by_holder`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_sayad_cheque_by_transfer"></a>

### API 084 — استعلام چک با شناسه صیادی برای انتقال

شناسه قرارداد: `inquiry_sayad_cheque_by_transfer`

استعلام چک با شناسه صیادی برای انتقال را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByTransfer` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مشتری دارنده/گیرنده مجاز باشد؛ استعلام برای نسخه جاری چک ثبت می‌شود و به‌تنهایی زمینه انتقال دلخواه نمی‌سازد.

**رفتار و اثر بر وضعیت:** صلاحیت دارنده/گیرنده را بررسی و استعلام لازم برای انتقال همان نسخه چک را ثبت می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 51؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInquerySayadByTransferResponse) | Cheque-Service-Reference.docx؛ جدول 52؛ نام جدول: data |
| `$.data.allowedAcceptActionType` | اصلی | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | عملیات مجاز - Enum SayadChequeAllowedTransferActionTypeWS: | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: allowedAcceptActionType |
| `$.data.allowedAcceptActionTypeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی allowedAcceptActionType | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: allowedAcceptActionTypeTitle |
| `$.data.holders` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | دارندگان - طبق جدول SayadChequeTransferHolderBeanByTransfer | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: holders |
| `$.data.holders[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | دارندگان - طبق جدول SayadChequeTransferHolderBeanByTransfer | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: holders |
| `$.data.holders[].acceptanceStatus` | `anyOf[1]` | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت پذیرش - Enum SayadChequeAcceptanceStatusWS: | Cheque-Service-Reference.docx؛ جدول 54؛ نام جدول: acceptanceStatus |
| `$.data.holders[].acceptanceStatusTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی acceptanceStatus | Cheque-Service-Reference.docx؛ جدول 54؛ نام جدول: acceptanceStatusTitle |
| `$.data.holders[].lastActionDate` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ آخرین اقدام (Timestamp) | Cheque-Service-Reference.docx؛ جدول 54؛ نام جدول: lastActionDate |
| `$.data.receivers` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | گیرندگان - طبق جدول ChequeInquerySayadByTransfer | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: receivers |
| `$.data.receivers[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | گیرندگان - طبق جدول ChequeInquerySayadByTransfer | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: receivers |
| `$.data.receivers[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 55؛ نام جدول: name |
| `$.data.receivers[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 55؛ نام جدول: nationalId |
| `$.data.receivers[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType: | Cheque-Service-Reference.docx؛ جدول 55؛ نام جدول: personalityType |
| `$.data.receivers[].personalityTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی personalityType | Cheque-Service-Reference.docx؛ جدول 55؛ نام جدول: personalityTypeTitle |
| `$.data.receivers[].pervasiveId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی فراگیر | Cheque-Service-Reference.docx؛ جدول 55؛ نام جدول: pervasiveId |
| `$.data.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: amount |
| `$.data.bankCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد بانک | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: bankCode |
| `$.data.bankTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام بانک | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: bankTitle |
| `$.data.blockStatus` | اصلی | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت مسدودی - Enum SayadChequeBlockStatusWS | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: blockStatus |
| `$.data.blockStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی blockStatus | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: blockStatusTitle |
| `$.data.branchCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد شعبه | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: branchCode |
| `$.data.chequeMedia` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | نوع رسانه‌ی چک (کاغذی/دیجیتال) - Enum SayadChequeMediaWS | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: chequeMedia |
| `$.data.chequeMediaTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeMedia | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: chequeMediaTitle |
| `$.data.chequeStatus` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | وضعیت چک - Enum SayadChequeStatusWS: | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: chequeStatus |
| `$.data.chequeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeStatus | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: chequeStatusTitle |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: description |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: dueDate |
| `$.data.guaranteeStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت ضمانت - Enum SayadChequeGuaranteeStatusWS: | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: guaranteeStatus |
| `$.data.guaranteeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی guaranteeStatus | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: guaranteeStatusTitle |
| `$.data.locked` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | وضعیت قفل - Enum SayadChequeLockStatusWS: | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: locked |
| `$.data.lockedTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی locked | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: lockedTitle |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: reasonCodeTitle |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 51؛ نام جدول: sayadId |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 53؛ نام جدول: serialNumber |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/InquirySayadChequeByTransfer`، جدول درخواست 51، جدول پاسخ 52
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_sayad_cheque_by_transfer`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_sayad_cheque_by_giveback"></a>

### API 085 — استعلام چک با شناسه صیادی برای عودت

شناسه قرارداد: `inquiry_sayad_cheque_by_giveback`

استعلام چک با شناسه صیادی برای عودت را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Bank/v2/Cheque/InquirySayadChequeByGiveback` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

**مسیرهای جایگزین صریح همین عملیات:**

| روش و URL کامل | مأخذ اختلاف |
| --- | --- |
| `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByGiveback` | Cheque-Service-Reference.docx: endpoint summary table |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مشتری نقش مجاز عودت در چک داشته باشد؛ استعلام برای نسخه جاری لازم است.

**رفتار و اثر بر وضعیت:** صلاحیت دارنده/گیرنده را بررسی و استعلام لازم برای عودت همان نسخه چک را ثبت می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 59؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInquerySayadByGiveBackResponse) | Cheque-Service-Reference.docx؛ جدول 60؛ نام جدول: data |
| `$.data.allowedAcceptActionType` | اصلی | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | عملیات مجاز - Enum SayadChequeAllowedGivebackActionTypeWS: | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: allowedAcceptActionType |
| `$.data.allowedAcceptActionTypeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی allowedAcceptActionType | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: allowedAcceptActionTypeTitle |
| `$.data.holders` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | دارندگان - طبق جدول SayadChequeTransferHolderBeanByGiveBack | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: holders |
| `$.data.holders[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | دارندگان - طبق جدول SayadChequeTransferHolderBeanByGiveBack | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: holders |
| `$.data.holders[].acceptanceStatus` | `anyOf[1]` | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت پذیرش - Enum SayadChequeAcceptanceStatusWS: 0,1,2,3 | Cheque-Service-Reference.docx؛ جدول 62؛ نام جدول: acceptanceStatus |
| `$.data.holders[].acceptanceStatusTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی acceptanceStatus | Cheque-Service-Reference.docx؛ جدول 62؛ نام جدول: acceptanceStatusTitle |
| `$.data.holders[].lastActionDate` | `anyOf[1]` | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ آخرین اقدام (Timestamp) | Cheque-Service-Reference.docx؛ جدول 62؛ نام جدول: lastActionDate |
| `$.data.receivers` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | گیرندگان - طبق جدول ChequeInquerySayadByGiveBack | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: receivers |
| `$.data.receivers[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | گیرندگان - طبق جدول ChequeInquerySayadByGiveBack | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: receivers |
| `$.data.receivers[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 63؛ نام جدول: name |
| `$.data.receivers[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 63؛ نام جدول: nationalId |
| `$.data.receivers[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType: 0,1,2 | Cheque-Service-Reference.docx؛ جدول 63؛ نام جدول: personalityType |
| `$.data.receivers[].personalityTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی personalityType | Cheque-Service-Reference.docx؛ جدول 63؛ نام جدول: personalityTypeTitle |
| `$.data.receivers[].pervasiveId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی فراگیر | Cheque-Service-Reference.docx؛ جدول 63؛ نام جدول: pervasiveId |
| `$.data.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: amount |
| `$.data.bankCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد بانک | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: bankCode |
| `$.data.bankTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام بانک | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: bankTitle |
| `$.data.blockStatus` | اصلی | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | وضعیت مسدودی - Enum SayadChequeBlockStatusWS: 0,1,2,3 | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: blockStatus |
| `$.data.blockStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی blockStatus | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: blockStatusTitle |
| `$.data.branchCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد شعبه | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: branchCode |
| `$.data.chequeMedia` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | نوع رسانه‌ی چک (کاغذی/دیجیتال) - Enum SayadChequeMediaWS: 0,1 | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: chequeMedia |
| `$.data.chequeMediaTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeMedia | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: chequeMediaTitle |
| `$.data.chequeStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5, 6, 7, 8]` | بله | خیر | enum=[0,1,2,3,4,5,6,7,8] | وضعیت چک - Enum SayadChequeStatusWS: 0,1,2,3,4,5,6,7,8 | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: chequeStatus |
| `$.data.chequeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeStatus | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: chequeStatusTitle |
| `$.data.chequeType` | اصلی | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | نوع چک - Enum SayadChequeTypeWS: 0,1,2,3 | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: chequeType |
| `$.data.chequeTypeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی chequeType | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: chequeTypeTitle |
| `$.data.currency` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | ارز | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: currency |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: description |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: dueDate |
| `$.data.guaranteeStatus` | اصلی | `integer enum [0, 1, 2, 3, 4, 5]` | بله | خیر | enum=[0,1,2,3,4,5] | وضعیت ضمانت - Enum SayadChequeGuaranteeStatusWS: 0,1,2,3,4,5 | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: guaranteeStatus |
| `$.data.guaranteeStatusTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی guaranteeStatus | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: guaranteeStatusTitle |
| `$.data.locked` | اصلی | `integer enum [0, 1]` | بله | خیر | enum=[0,1] | وضعیت قفل - Enum SayadChequeLockStatusWS: 0,1 | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: locked |
| `$.data.lockedTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی locked | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: lockedTitle |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: reasonCodeTitle |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 59؛ نام جدول: sayadId |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: serialNumber |
| `$.data.seriesNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سری | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: seriesNumber |
| `$.data.sourceIban` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شبای مبدا | Cheque-Service-Reference.docx؛ جدول 61؛ نام جدول: sourceIban |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- فاصله‌های داخل مسیر چاپی حذف شده‌اند؛ بزرگی و کوچکی حروف مسیر حفظ شده و فقط aliasهای صریح ثبت شده‌اند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] Bank/v2/Cheque/InquirySayadChequeByGiveback`، جدول درخواست 59، جدول پاسخ 60
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_sayad_cheque_by_giveback`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-inquiry_sayad_receiver_name"></a>

### API 086 — استعلام شخص حقیقی یا حقوقی

شناسه قرارداد: `inquiry_sayad_receiver_name`

استعلام شخص حقیقی یا حقوقی را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadReceiverName` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** nationalId در داده اشخاص آزمایشی موجود باشد و مشتری به sayadId دسترسی داشته باشد.

**رفتار و اثر بر وضعیت:** برای گیرنده موجود در داده مصنوعی، نام و نوع شخصیت نمونه برمی‌گرداند؛ مشتری درخواست‌کننده باید به چک دسترسی داشته باشد.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalId", "sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 67؛ نام جدول: nationalId |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 67؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول ChequeInquerySayadReceiverResponse) | Cheque-Service-Reference.docx؛ جدول 68؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول ChequeInquerySayadReceiverItem | Cheque-Service-Reference.docx؛ جدول 69؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول ChequeInquerySayadReceiverItem | Cheque-Service-Reference.docx؛ جدول 69؛ نام جدول: items |
| `$.data.items[].inquiryResult` | `anyOf[1]` | `integer enum [0, 1, 2, 3]` | بله | خیر | enum=[0,1,2,3] | نتیجه‌ی استعلام - Enum InquiryReceiverNameResultWS: 0,1,2,3 | Cheque-Service-Reference.docx؛ جدول 70؛ نام جدول: inquiryResult |
| `$.data.items[].inquiryResultTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی inquiryResult | Cheque-Service-Reference.docx؛ جدول 70؛ نام جدول: inquiryResultTitle |
| `$.data.items[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 70؛ نام جدول: name |
| `$.data.items[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 67؛ نام جدول: nationalId |
| `$.data.items[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType: 0,1,2 | Cheque-Service-Reference.docx؛ جدول 70؛ نام جدول: personalityType |
| `$.data.items[].personalityTypeTitle` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی personalityType | Cheque-Service-Reference.docx؛ جدول 70؛ نام جدول: personalityTypeTitle |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/InquirySayadReceiverName`، جدول درخواست 67، جدول پاسخ 68
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_sayad_receiver_name`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-init_issue_sayad_cheque"></a>

### API 087 — ثبت اولیه اطلاعات چک

شناسه قرارداد: `init_issue_sayad_cheque`

پیش‌نویس اولیه ثبت چک صیادی را ایجاد می‌کند؛ ثبت نهایی با IssueSayadCheque مرحله جداگانه است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/InitIssueSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** برگ چک بلااستفاده متعلق به مشتری باشد؛ requestId خروجی را در مراحل بعد نگه دارید.

**رفتار و اثر بر وضعیت:** برای برگ بلااستفاده متعلق به مشتری، requestId پیش‌نویس صدور ایجاد می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 74؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول InitIssueResponse) | Cheque-Service-Reference.docx؛ جدول 75؛ نام جدول: data |
| `$.data.requestId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 76؛ نام جدول: requestId |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/InitIssueSayadCheque`، جدول درخواست 74، جدول پاسخ 75
- قرارداد اجرایی: `contracts/operations.json`، ردیف `init_issue_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-update_issue_sayad_cheque"></a>

### API 088 — ویرایش اطلاعات اولیه چک

شناسه قرارداد: `update_issue_sayad_cheque`

اطلاعات پیش‌نویس ثبت چک از جمله مبلغ، تاریخ و گیرندگان را ویرایش می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/UpdateIssueSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** requestId پیش‌نویس مشتری، سپرده و سریال مطابق، مبلغ ریال صحیح، تاریخ معتبر و گیرندگان شناخته‌شده لازم‌اند؛ ویرایش، نیاز به بازبینی دوباره ایجاد می‌کند.

**رفتار و اثر بر وضعیت:** سپرده، سریال، مبلغ صحیح ریال، تاریخ و گیرندگان را کنترل و پیش‌نویس بازبینی‌نشده را تغییر می‌دهد.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId", "amount", "description", "reasonCode", "dueDate", "depositNumber", "serialNumber", "receivers"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: requestId |
| `$.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: amount |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: description |
| `$.reasonCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: reasonCode |
| `$.dueDate` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: dueDate |
| `$.depositNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: depositNumber |
| `$.serialNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: serialNumber |
| `$.receivers` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | گیرندگان | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: receivers |
| `$.receivers[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | گیرندگان | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: receivers |
| `$.receivers[].name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 81؛ نام جدول: name |
| `$.receivers[].nationalId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 81؛ نام جدول: nationalId |
| `$.receivers[].personalityType` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع شخصیت (حقیقی/حقوقی) | Cheque-Service-Reference.docx؛ جدول 81؛ نام جدول: personalityType |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول UpdateIssueResponse) | Cheque-Service-Reference.docx؛ جدول 82؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول GetIssueSelectedRecipient | Cheque-Service-Reference.docx؛ جدول 83؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول GetIssueSelectedRecipient | Cheque-Service-Reference.docx؛ جدول 83؛ نام جدول: items |
| `$.data.items[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 81؛ نام جدول: name |
| `$.data.items[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 81؛ نام جدول: nationalId |
| `$.data.items[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType: 0,1,2 | Cheque-Service-Reference.docx؛ جدول 81؛ نام جدول: personalityType |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: serialNumber |
| `$.data.requestId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: requestId |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: depositNumber |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 83؛ نام جدول: sayadId |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 83؛ نام جدول: reasonCodeTitle |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: dueDate |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: description |
| `$.data.amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 80؛ نام جدول: amount |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- مبلغ چک در UpdateIssue از نوع double و در GetIssue از نوع long nullable است. محدودکردن مبلغ به ریال صحیح سیاست شبیه‌ساز است.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/UpdateIssueSayadCheque`، جدول درخواست 80، جدول پاسخ 82
- قرارداد اجرایی: `contracts/operations.json`، ردیف `update_issue_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-get_issue_sayad_cheque"></a>

### API 089 — دریافت اطلاعات اولیه چک

شناسه قرارداد: `get_issue_sayad_cheque`

پیش‌نویس ذخیره‌شده ثبت چک را برای بازبینی یا ادامه ثبت بازیابی می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/GetIssueSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** requestId از پیش‌نویس قابل دسترس خود مشتری باشد؛ اگر کامل باشد، خواندن آن علامت بازبینی را ثبت می‌کند.

**رفتار و اثر بر وضعیت:** پیش‌نویس مجاز را می‌خواند و اگر کامل باشد آن را بازبینی‌شده علامت می‌زند؛ این خواندن تغییر وضعیت هم دارد.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 88؛ نام جدول: requestId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول GetIssueResponse) | Cheque-Service-Reference.docx؛ جدول 89؛ نام جدول: data |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فهرست اقلام - طبق جدول GetIssueSelectedRecipientDto | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: items |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | فهرست اقلام - طبق جدول GetIssueSelectedRecipientDto | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: items |
| `$.data.items[].name` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام | Cheque-Service-Reference.docx؛ جدول 91؛ نام جدول: name |
| `$.data.items[].nationalId` | `anyOf[1]` | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 91؛ نام جدول: nationalId |
| `$.data.items[].personalityType` | `anyOf[1]` | `integer enum [0, 1, 2]` | بله | خیر | enum=[0,1,2] | نوع شخصیت (حقیقی/حقوقی) - Enum PersonalityType: 0,1,2 | Cheque-Service-Reference.docx؛ جدول 91؛ نام جدول: personalityType |
| `$.data.serialNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سریال | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: serialNumber |
| `$.data.requestId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 88؛ نام جدول: requestId |
| `$.data.depositNumber` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شماره سپرده | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: depositNumber |
| `$.data.sayadId` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: sayadId |
| `$.data.reasonCode` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | کد دلیل | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: reasonCode |
| `$.data.reasonCodeTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان متنی reasonCode | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: reasonCodeTitle |
| `$.data.dueDate` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: dueDate |
| `$.data.description` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: description |
| `$.data.amount` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مبلغ (ریال) | Cheque-Service-Reference.docx؛ جدول 90؛ نام جدول: amount |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- مبلغ چک در UpdateIssue از نوع double و در GetIssue از نوع long nullable است. محدودکردن مبلغ به ریال صحیح سیاست شبیه‌ساز است.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/GetIssueSayadCheque`، جدول درخواست 88، جدول پاسخ 89
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_issue_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-issue_sayad_cheque"></a>

### API 090 — ثبت چک

شناسه قرارداد: `issue_sayad_cheque`

چک صیادی آماده‌شده در مراحل قبلی را ثبت نهایی می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/IssueSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** پیش‌نویس کامل باشد و پس از آخرین ویرایش با get_issue_sayad_cheque بازبینی شده باشد؛ reminder فقط تنظیم یادآور است.

**رفتار و اثر بر وضعیت:** پیش‌نویس کامل و بازبینی‌شده را به چک در انتظار پذیرش گیرندگان تبدیل می‌کند و یادآور اختیاری را ذخیره می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId", "reminder"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 95؛ نام جدول: requestId |
| `$.reminder` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | یادآور | Cheque-Service-Reference.docx؛ جدول 95؛ نام جدول: reminder |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) | Cheque-Service-Reference.docx؛ جدول 96؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/IssueSayadCheque`، جدول درخواست 95، جدول پاسخ 96
- قرارداد اجرایی: `contracts/operations.json`، ردیف `issue_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-get_selected_cheque_recipients"></a>

### API 091 — دریافت گیرنده منتخب

شناسه قرارداد: `get_selected_cheque_recipients`

دریافت گیرنده منتخب را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/bank/v2/Cheque/GetSelectedRecipient` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فهرست شخصی مالک توکن خوانده می‌شود؛ schema داده بانک کامل نیست.

**رفتار و اثر بر وضعیت:** گیرندگان ذخیره‌شده مختص مشتری را با شکل محلی data برمی‌گرداند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `unspecified JSON \| null` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | خروجی سرویس (ساختار آن در Swagger تعریف نشده است) | Cheque-Service-Reference.docx؛ جدول 99؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- ساختار data در این بخش از سند تعریف نشده است؛ گاهی جدول object و مثال رشته است. JSON آزاد قرارداد محلی و نتیجه شبیه‌ساز یک نمونه محلی محسوب می‌شود.
- فاصله‌های داخل مسیر چاپی حذف شده‌اند؛ بزرگی و کوچکی حروف مسیر حفظ شده و فقط aliasهای صریح ثبت شده‌اند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- ساختار اختصاصی data از سند قابل استخراج کامل نیست. جدول زیر آزادی schema محلی را نشان می‌دهد؛ شکل نمونه داده شبیه‌ساز قرارداد نهایی بانک نیست.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [GET] bank /v2/Cheque/GetSelectedRecipient`، جدول پاسخ 99
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_selected_cheque_recipients`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-remove_selected_cheque_recipient"></a>

### API 092 — حذف گیرنده منتخب

شناسه قرارداد: `remove_selected_cheque_recipient`

حذف گیرنده منتخب را طبق ورودی و خروجی زیر انجام می‌دهد.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/RemoveSelectedRecipient` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** nationalId متعلق به یک گیرنده ذخیره‌شده در فهرست شخصی باشد.

**رفتار و اثر بر وضعیت:** گیرنده منتخب را از فهرست شخصی مشتری حذف می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد/شناسه‌ی ملی | Cheque-Service-Reference.docx؛ جدول 103؛ نام جدول: nationalId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) نام در جدول سند: Data؛ نام مصرفی این schema: data. | Cheque-Service-Reference.docx؛ جدول 104؛ نام جدول: Data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- جدول بعضی کلیدها را با حرف بزرگ و نمونه JSON/قاعده عمومی camelCase با حرف کوچک نوشته است. قرارداد محلی در موارد مشخص شکل camelCase را ترجیح داده است.
- فاصله‌های داخل مسیر چاپی حذف شده‌اند؛ بزرگی و کوچکی حروف مسیر حفظ شده و فقط aliasهای صریح ثبت شده‌اند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank /v2/Cheque/RemoveSelectedRecipient`، جدول درخواست 103، جدول پاسخ 104
- قرارداد اجرایی: `contracts/operations.json`، ردیف `remove_selected_cheque_recipient`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-set_cheque_reminder"></a>

### API 093 — ثبت یادآور چک

شناسه قرارداد: `set_cheque_reminder`

یادآور مرتبط با چک را ثبت می‌کند؛ تحقق اعلان زمان‌بندی‌شده نیازمند بررسی جداگانه رفتار شبیه‌ساز است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/ReminderCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مشتری به چک دسترسی داشته باشد؛ enable و زمان مطابق schema باشند. ثبت یادآور باعث ارسال واقعی اعلان نمی‌شود.

**رفتار و اثر بر وضعیت:** تنظیم یادآور چک مجاز را پایدار می‌کند؛ تایمر/اعلان واقعی در شبیه‌ساز اجرا نمی‌شود.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["enable", "dueDate", "sayadId", "description"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.enable` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | فعال بودن | Cheque-Service-Reference.docx؛ جدول 107؛ نام جدول: enable |
| `$.dueDate` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ سررسید (Timestamp) | Cheque-Service-Reference.docx؛ جدول 107؛ نام جدول: dueDate |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 107؛ نام جدول: sayadId |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 107؛ نام جدول: description |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) | Cheque-Service-Reference.docx؛ جدول 108؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- تنظیم پایدار می‌شود؛ موتور زمان‌بندی اجرای اعلان/پرداخت در این شبیه‌ساز وجود ندارد. سند نیز قرارداد زمان‌بند را کامل نکرده است.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/ReminderCheque`، جدول درخواست 107، جدول پاسخ 108
- قرارداد اجرایی: `contracts/operations.json`، ردیف `set_cheque_reminder`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-accept_or_reject_sayad_cheque"></a>

### API 094 — تایید یا عدم تایید چک

شناسه قرارداد: `accept_or_reject_sayad_cheque`

ذی‌نفع، دریافت چک صیادی را طبق وضعیت درخواست تأیید یا رد می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/AcceptOrRejectSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** مشتری گیرنده مجاز و استعلام دارنده برای نسخه جاری ثبت شده باشد. تصمیم یک گیرنده، جای تصمیم دیگر گیرندگان را نمی‌گیرد.

**رفتار و اثر بر وضعیت:** پس از استعلام معتبر، تصمیم هر گیرنده را ثبت می‌کند؛ پذیرش همه گیرندگان دارندگان را تغییر می‌دهد و رد، چک را ردشده می‌کند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["accept", "sayadId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.accept` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | پذیرش (true) یا رد (false) | Cheque-Service-Reference.docx؛ جدول 112؛ نام جدول: accept |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 112؛ نام جدول: sayadId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | در این سرویس خالی است ({}) | Cheque-Service-Reference.docx؛ جدول 113؛ نام جدول: data |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/AcceptOrRejectSayadCheque`، جدول درخواست 112، جدول پاسخ 113
- قرارداد اجرایی: `contracts/operations.json`، ردیف `accept_or_reject_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-transfer_sayad_cheque"></a>

### API 095 — انتقال چک

شناسه قرارداد: `transfer_sayad_cheque`

چک را بر اساس requestId انتقال می‌دهد؛ API ساخت شناسه انتقال و اتصال آن به گیرندگان در اسناد موجود ارائه نشده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/TransferSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** فقط requestId زمینه انتقال آماده fixture، نقش دارنده و استعلام معتبر انتقال قابل استفاده است؛ API ساخت زمینه انتقال جدید در اسناد وجود ندارد.

**رفتار و اثر بر وضعیت:** فقط requestId انتقال ازپیش‌تعریف‌شده در fixture را می‌پذیرد؛ مسیر ساخت این شناسه در مستند موجود نیست؛ fixture فعلی دو زمینه آماده دارد، اما ایجاد انتقال جدید دلخواه از API ممکن نیست.

**خطاهای محتمل محلی:** requestId خارج از زمینه‌های آماده یا نقش/استعلام ناسازگار رد می‌شود؛ API عمومی برای ساخت زمینه جدید از داده دلخواه وجود ندارد. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["requestId"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.requestId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی درخواست | Cheque-Service-Reference.docx؛ جدول 117؛ نام جدول: requestId |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول TransferSayadResponse) | Cheque-Service-Reference.docx؛ جدول 118؛ نام جدول: data |
| `$.data.result` | اصلی | `integer enum [0, 1, 2, 3, 4]` | بله | خیر | enum=[0,1,2,3,4] | نتیجه‌ی عملیات - Enum طبق جدول (TransferSayadChequeResultWS) | Cheque-Service-Reference.docx؛ جدول 119؛ نام جدول: result |
| `$.data.resultTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان نتیجه | Cheque-Service-Reference.docx؛ جدول 119؛ نام جدول: resultTitle |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.
- انتقال چک فقط requestId می‌گیرد؛ هیچ API مستندی برای ساخت این شناسه و اتصال گیرنده انتقال ارائه نشده است. اجرای کامل جریان انتقال نیازمند قرارداد تکمیلی است.
- دو زمینه v21DemoTransferContext در fixture فعلی آماده‌اند؛ requestId جدید انتقال قابل ایجاد از APIهای موجود نیست.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/TransferSayadCheque`، جدول درخواست 117، جدول پاسخ 118
- قرارداد اجرایی: `contracts/operations.json`، ردیف `transfer_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="op-give_back_sayad_cheque"></a>

### API 096 — عودت چک

شناسه قرارداد: `give_back_sayad_cheque`

عودت چک صیادی را طبق اطلاعات درخواست ثبت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/bank/v2/Cheque/GiveBackSayadCheque` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** نقش دارنده و وضعیت چک اجازه عودت بدهند و استعلام عودت برای نسخه جاری ثبت شده باشد.

**رفتار و اثر بر وضعیت:** پس از استعلام معتبر و کنترل وضعیت، دارنده قبلی را در وضعیت چک بازمی‌گرداند.

**خطاهای محتمل محلی:** مالکیت یا نقش نامعتبر، چک/پیش‌نویس ناموجود، تاریخ/مبلغ/گیرنده نامعتبر، استعلام قدیمی، ترتیب صدور ناقص یا requestId انتقال غیرقابل شناسایی؛ فقط کنترل‌های مربوط به همان مرحله اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sayadId", "description"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sayadId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صیادی چک | Cheque-Service-Reference.docx؛ جدول 123؛ نام جدول: sayadId |
| `$.description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات | Cheque-Service-Reference.docx؛ جدول 123؛ نام جدول: description |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول GiveBackSayadResponse) | Cheque-Service-Reference.docx؛ جدول 124؛ نام جدول: data |
| `$.data.result` | اصلی | `integer enum [0, 1, 2, 3, 4]` | بله | خیر | enum=[0,1,2,3,4] | نتیجه‌ی عملیات - Enum طبق جدول (TransferSayadChequeResultWS) | Cheque-Service-Reference.docx؛ جدول 125؛ نام جدول: result |
| `$.data.resultTitle` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | عنوان نتیجه | Cheque-Service-Reference.docx؛ جدول 125؛ نام جدول: resultTitle |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- علامت «-» در ستون Nullable به‌تنهایی الزام حضور یا nullپذیری را تعیین نمی‌کند. required و ممنوعیت null برای چنین فیلدهایی تفسیر محلی‌اند؛ Yes و اجازه حذف نیز باید از هم تفکیک شوند.
- تاریخ‌های long چک Timestamp نامیده شده‌اند ولی ثانیه/میلی‌ثانیه مشخص نیست. شبیه‌ساز از ثانیه Unix استفاده می‌کند.

#### منابع اصلی و محل قرارداد

- [S06](#source-s06) `Cheque-Service-Reference.docx`، بخش `API name: [POST] bank/v2/Cheque/GiveBackSayadCheque`، جدول درخواست 123، جدول پاسخ 124
- قرارداد اجرایی: `contracts/operations.json`، ردیف `give_back_sayad_cheque`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/cheque.py`، تابع `dispatch`.

---

<a id="group-investment"></a>

## ۹. سجام و سرمایه‌گذاری

برای این گروه، علاوه بر Bearer، ورود معتبر بانکی لازم است. کد سجام آزمایشی را درخواست و برای صندوق‌های موردنظر تأیید کنید، سپس دارایی/درخواست/گردش را بخوانید. شناسه صندوق، `fundRegisterCode` و `fundSeoRegisterNo` را از فیلد درست پاسخ بردارید؛ این سه نام الزاماً قابل جایگزینی نیستند.

در جریان ابطال، اعتبارسنجی با مبلغ ریالی و ثبت ابطال با تعداد واحد انجام می‌شود. شبیه‌ساز اعتبارسنجی کوتاه‌عمر و مقید به نشست را نگه می‌دارد و پس از ثبت، واحدها را رزرو و درخواست `Pending` ایجاد می‌کند. تسویه وجه و محاسبه نهایی NAV انجام نمی‌شود. صفحه‌بندی این گروه از ۱ و تاریخ فیلترهای آن ISO میلادی است؛ این‌ها سیاست صریح محلی برای بخش‌های نامشخص سند هستند.

<a id="op-get_sejam_token"></a>

### API 097 — درخواست کد تأیید سجام

شناسه قرارداد: `get_sejam_token`

کد تأیید سجام را برای کد ملی موجود در query درخواست می‌کند؛ پیش‌نیاز ورود به خدمات بانکی در سند سرمایه‌گذاری آمده است.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/Investment/GetSejamToken` |
| محل ورودی | پارامتر query؛ بدنه GET ممنوع است. مقادیر query به صورت رشته منتقل می‌شوند. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** nationalCode در query با مالک Bearer یکسان باشد؛ GET بدنه ندارد و نشست بانکی لازم است.

**رفتار و اثر بر وضعیت:** هویت query را با مالک توکن تطبیق و رمز سجام مصنوعی ایجاد می‌کند؛ دریافت پیامک واقعی انجام نمی‌شود.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["nationalCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی کاربر | Investment-Service-Reference.pdf؛ صفحه 5؛ جدول 2 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 5, 6 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- nationalCode در GetSejamToken و id در GetDetail پارامتر query هستند؛ آن‌ها را در بدنه GET ارسال نکنید.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_sejam_token`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-check_sejam_token"></a>

### API 098 — تأیید کد سجام برای صندوق‌های انتخابی

شناسه قرارداد: `check_sejam_token`

کد تأیید سجام را برای صندوق‌های انتخاب‌شده بررسی می‌کند تا مشتری در جریان صدور/ابطال شناخته شود.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/CheckSejamToken` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** sejamToken همان OTP درخواست‌شده و فهرست fundSeoRegisterNumbers شامل صندوق‌های مصنوعی شناخته‌شده باشد.

**رفتار و اثر بر وضعیت:** رمز سجام را بررسی و فهرست صندوق‌های تأییدشده برای مشتری را ذخیره می‌کند.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["sejamToken", "fundSeoRegisterNumbers"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.sejamToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد تأیید سجام دریافتی کاربر | Investment-Service-Reference.pdf؛ صفحه 6؛ جدول 4 |
| `$.fundSeoRegisterNumbers` | اصلی | `array<string>` | بله | خیر | در schema قید بیشتری ثبت نشده | لیست شناس هی صندو قهایی که کاربر قصد سرمایهگذاری در آنها را دار د | Investment-Service-Reference.pdf؛ صفحه 6؛ جدول 4 |
| `$.fundSeoRegisterNumbers[]` | اصلی | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | لیست شناسه‌ی صندو قهایی که کاربر قصد سرمایهگذاری در آنها را دار د | Investment-Service-Reference.pdf؛ صفحه 6؛ جدول 4؛ نام جدول: fundSeoRegisterNumbers |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 6, 7 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `check_sejam_token`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-get_active_investment_funds"></a>

### API 099 — فهرست صندوق‌های سرمایه‌گذاری فعال

شناسه قرارداد: `get_active_investment_funds`

فهرست صندوق‌های فعال، قیمت، بازدهی و تنظیمات صدور و ابطال را دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/Investment/GetActiveInvestmentFunds` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** نشست بانکی معتبر؛ صندوق‌ها، NAV و تنظیمات از fixture می‌آیند.

**رفتار و اثر بر وضعیت:** فهرست دو صندوق مصنوعی با تنظیمات و NAV ثابت fixture را برمی‌گرداند.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `array<object>` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 7, 8, 9, 10, 11 |
| `$.data[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 7, 8, 9, 10, 11 |
| `$.data[].id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].fundRegisterCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | GetFundDetails کد ثبت صندوق؛ ورودی | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].fundName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام صندوق | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].minimumCapitalUnit` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | حداقل واحد سرمایهگذاری | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].liquidityGurantor1` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ضامن نقدشوندگی اول | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].liquidityGurantor2` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ضامن نقدشوندگی دوم | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].guaranteeRate` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | نرخ تضمی ن | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].marketMaker` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | بازارگردا ن | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].profitGurantor` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ضامن سود | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].dailyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده روزانه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].weeklyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده هفتگی (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].monthlyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ماهانه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].overallReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده از ابتدای فعالیت (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].quarterReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده سهماهه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].annualReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ساالنه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].profitPeriod` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | دورهی پرداخت سود | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].continuousProfit` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | سود مستم ر | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].maximumCapitalUnit` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | حداکثر واحد سرمایهگذاری | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].issuanceWage` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | کارمزد صدور | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].redemtionWage` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | کارمزد ابطال | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].semiYearly` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ششماهه (درصد) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].profitDay` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | روز پرداخت سو د | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].fundTypeTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].managerName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].investmentManager` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر سرمایهگذاری | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].auditor` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حسابر س | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].custodian` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | متولی | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].registrationManager` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر ثبت | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].publishDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ انتشار اطالعات | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].remainedUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | واحدهای باقیماندهی قابل صدور | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].startDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ شروع فعالیت صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].redemption` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | قیمت ابطال هر واحد (ریال) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].issuance` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | قیمت صدور هر واحد (ریال) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].nav` | اصلی | `object` | بله | خیر | additionalProperties=false | NavModel NAV آخرین اطالعات (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].nav.date` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV تاریخ | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.localDate` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | NAV تاریخ شمسی | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.cancelNav` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV ابطال (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.subscriptionNav` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV صدور (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.statisticNav` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV آماری (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.totalNetAssetValue` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | ارزش خالص کل داراییهای صندوق (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.totalUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل واحدها | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.totalInvestor` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد سرمایهگذارا ن | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.totalCancelUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل واحدهای ابطالشده | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.totalSubscriptionUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل واحدهای صادرشده | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data[].nav.groupId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی گروه | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 1 |
| `$.data[].nav.groupName` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام گروه | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 1 |
| `$.data[].setting` | اصلی | `object` | بله | خیر | additionalProperties=false | تنظیمات صدور و ابطال (طبق جدول InvestmentFundSettingViewModel ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].setting.startTimeIssuance` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت شروع ثبت درخواست صدور با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.endTimeIssuance` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت پایان ثبت درخواست صدور با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.startTimeRedemption` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت شروع ثبت درخواست ابطال با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.endTimeRedemption` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت پایان ثبت درخواست ابطال با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.activeDaysOfWeek` | اصلی | `array<integer enum [0, 1, 2, 3, 4, 5, 6]>` | بله | خیر | در schema قید بیشتری ثبت نشده | روزهای فعال صندوق در هفته؛ یکشنبه=0 تا شنبه=6. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.activeDaysOfWeek[]` | اصلی | `integer enum [0, 1, 2, 3, 4, 5, 6]` | وابسته به ساختار والد | خیر | enum=[0,1,2,3,4,5,6] | 6 0 شنبه)= یکشنبه تا =روزهای فعال صندوق در هفته ( | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: activeDaysOfWeek |
| `$.data[].setting.minIssuanceAsset` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | حداقل تعداد واحد صدور | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.maxIssuanceAsset` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | حداکثر تعداد واحد قابل صدور | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.minRedemptionAsset` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | حداقل تعداد واحد ابطال | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.maxRedemptionAsset` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | حداکثر تعداد واحد قابل ابطال | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.maxPayPerIssuanceRequest` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سقف مبلغ پرداخت در هر درخواست صدور (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.updateTime` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت به‌روزرسانی قیمت صدور و ابطال با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.minimumAssets` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | حداقل دارایی | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.annualReturn` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | بازده سالانه | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].setting.checkMinimumAssets` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | بررسی شدن حداقل دارایی | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data[].wageSettings` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | WageSettingModel لیست کارمزدها (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].wageSettings[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | WageSettingModel لیست کارمزدها (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: wageSettings |
| `$.data[].wageSettings[].name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | عنوان کارمزد | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 2 |
| `$.data[].wageSettings[].value` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مقدار کارمزد | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 2 |
| `$.data[].wageSettings[].description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات کارمزد | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 2 |
| `$.data[].fileAddressStatute` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس فایل اساسنامهی صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].fileAddressOmid` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس فایل امیدنامهی صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].descriptionIssuance` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات صدو ر | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].descriptionRedemption` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات ابطال | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].contactUs` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | اطالعات تماس صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data[].iconUrl` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس آیکون صندو ق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 7، 8، 9، 10، 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_active_investment_funds`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-get_investment_profile"></a>

### API 100 — دارایی سرمایه‌گذار در صندوق‌ها

شناسه قرارداد: `get_investment_profile`

دارایی مشتری در صندوق‌های انتخابی را با ارزش‌ها و تعداد واحدهای مستند دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/GetInvestmentProfile` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** برای fundSeoRegisterNoList تأیید سجام محلی انجام شده باشد؛ شناسه‌ها را از فهرست صندوق‌ها بردارید.

**رفتار و اثر بر وضعیت:** پس از کنترل تأیید سجام، دارایی آزاد، وثیقه و واحدهای در انتظار را برای صندوق‌های درخواستی محاسبه می‌کند.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["fundSeoRegisterNoList"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.fundSeoRegisterNoList` | اصلی | `array<string>` | بله | خیر | در schema قید بیشتری ثبت نشده | لیست شناس هی صندو قها | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 1 |
| `$.fundSeoRegisterNoList[]` | اصلی | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | لیست شناسه‌ی صندو قها | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 1؛ نام جدول: fundSeoRegisterNoList |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `array<object>` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 11, 12, 13 |
| `$.data[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 11, 12, 13 |
| `$.data[].remainingUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحدهای باقیماندهی سرمایهگذار | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].guaranteeCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحدهای وثیقهشده | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].remainingWithGuaranteeAndRequest` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | ارزش واحدهای باقیماندهی سرمایهگذار | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].requestForCancellationCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد درخواس تهای ابطال سرمایهگذار | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].cancelRequestInWaitCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحدهای در حال ابطال | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].fundSeoRegisterNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].fundRegisterCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد صندوق | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].fundSeoRegisterTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | عنوان صندو ق | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].fundTypeTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع صندوق | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].dailyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده روزانه (درصد) | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].weeklyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده هفتگی (درصد) | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].monthlyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ماهانه (درصد) | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].overallReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده از ابتدای فعالیت (درصد) | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].quarterReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده سهماهه (درصد) | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].semiYearly` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ششماهه (درصد) | Investment-Service-Reference.pdf؛ صفحه 12؛ جدول 3 |
| `$.data[].annualReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ساالنه (درصد) | Investment-Service-Reference.pdf؛ صفحه 13؛ جدول 1 |
| `$.data[].managerName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر صندوق | Investment-Service-Reference.pdf؛ صفحه 13؛ جدول 1 |
| `$.data[].auditor` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حسابر س | Investment-Service-Reference.pdf؛ صفحه 13؛ جدول 1 |
| `$.data[].redemption` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | قیمت ابطال هر واحد (ریال) | Investment-Service-Reference.pdf؛ صفحه 13؛ جدول 1 |
| `$.data[].issuance` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | قیمت صدور هر واحد (ریال) | Investment-Service-Reference.pdf؛ صفحه 13؛ جدول 1 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 11، 12، 13
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_investment_profile`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-get_investment_appeals"></a>

### API 101 — فهرست درخواست‌های صدور و ابطال

شناسه قرارداد: `get_investment_appeals`

درخواست‌های صدور و ابطال را با فیلترها، صفحه‌بندی و ترتیب موردنظر دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/GetAppeals` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** صندوق‌های درخواستی مجاز باشند؛ pageNumber از 1، pageSize بین 1 و 100، تاریخ ISO و فیلتر/مرتب‌سازی در دامنه محلی باشد.

**رفتار و اثر بر وضعیت:** درخواست‌های مصنوعی سرمایه‌گذاری مشتری را با فیلتر نوع/وضعیت/تاریخ، مرتب‌سازی و صفحه‌بندی برمی‌گرداند؛ وضعیت موجود Pending است.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["pageNumber", "pageSize", "fromDate", "toDate", "fromConfirmDate", "toConfirmDate", "fundSeoRegisterNoList", "type", "status", "sortFields"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.pageNumber` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی صفح ه | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.pageSize` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد رکورد در هر صفحه | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.fromDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ابتدای بازهی تاریخ درخواس ت | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.toDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | انتهای بازهی تاریخ درخواس ت | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.fromConfirmDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ابتدای بازهی تاریخ تأیید | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.toConfirmDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | انتهای بازهی تاریخ تأیید | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.fundSeoRegisterNoList` | اصلی | `array<string>` | بله | خیر | در schema قید بیشتری ثبت نشده | لیست شناس هی صندو قها | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.fundSeoRegisterNoList[]` | اصلی | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | لیست شناسه‌ی صندو قها | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1؛ نام جدول: fundSeoRegisterNoList |
| `$.type` | اصلی | `array<string>` | بله | خیر | در schema قید بیشتری ثبت نشده | typeKey فیلتر نوع درخواست (مقادیر ) | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.type[]` | اصلی | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | سند برای این فیلد توضیح معنایی کامل ارائه نکرده است؛ نام، نوع و محدودیت‌های موجود عیناً ثبت شده‌اند. [توضیح معنایی در سند مشخص نشده] | Investment-Service-Reference.pdf؛ صفحات 13, 14, 15, 16, 17 |
| `$.status` | اصلی | `array<string>` | بله | خیر | در schema قید بیشتری ثبت نشده | stateKey فیلتر وضعیت درخواست (مقادیر ) | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |
| `$.status[]` | اصلی | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | stateKey فیلتر وضعیت درخواست (مقادیر ) | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1؛ نام جدول: status |
| `$.sortFields` | اصلی | `object` | بله | خیر | در schema قید بیشتری ثبت نشده | مقدار (نام فیلد و جهت/فیلدهای مرتبسازی بهصورت کلید مرتبسازی) | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 1 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 13, 14, 15, 16, 17 |
| `$.data.items` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | AppealViewModel لیست درخواس تها (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.items[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | AppealViewModel لیست درخواس تها (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3؛ نام جدول: items |
| `$.data.items[].id` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی سرمایهگذار | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].typeName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | عنوان نوع درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].typeCode` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | کد نوع درخواست | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].typeKey` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کلید نوع درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].stateName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | عنوان وضعیت درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].stateKey` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کلید وضعیت درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].stateCode` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | کد وضعیت درخواست | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].amount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ درخواست (ریال ) | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].count` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحد | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].fixedWage` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | کارمزد ثابت (ریال) | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].variableWage` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | کارمزد متغیر (ریال) | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].formSerial` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | سریال فرم درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].requestDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ درخواس ت | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].confirmDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ تأیید | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].navDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV تاریخ مبنا | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].navValue` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV مؤثر (صدور یا ابطال) | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].fundSeoRegisterNumber` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].receivingBranchId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی شعبهی دریافتکننده | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].branchId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی شعبه | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].userName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری ثبتکنندهی درخواست | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 2 |
| `$.data.items[].fund` | اصلی | `object` | بله | خیر | additionalProperties=false | اطالعات خالصهی صندوق (طبق جدول FundBriefViewModel ) | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 1 |
| `$.data.items[].fund.id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی صندوق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.title` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | عنوان صندو ق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.abstract` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | خالص هی معرفی صندوق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.logoImage` | اصلی | `object` | بله | خیر | additionalProperties=false | LogoImageViewModel لوگوی صندوق (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.logoImage.alternativeText` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | متن جایگزین تصویر | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImage.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس تصوی ر | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImage.fileName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام فایل | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImage.fileExtension` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | پسوند فایل | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImage.fileFullName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کامل فایل | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImageThumbnail` | اصلی | `object` | بله | خیر | additionalProperties=false | LogoImageViewModel تصویر کوچک لوگو (ساختار مشابه ) | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.logoImageThumbnail.alternativeText` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | متن جایگزین تصویر | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImageThumbnail.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس تصوی ر | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImageThumbnail.fileName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام فایل | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImageThumbnail.fileExtension` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | پسوند فایل | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.logoImageThumbnail.fileFullName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کامل فایل | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 3 |
| `$.data.items[].fund.baseAddress` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس پایهی صندوق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.websiteUrl` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وبسایت صندوق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.priority` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | اولویت نمایش | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.isVisible` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | قابل نمایش بودن | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.seoRegisterNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.apiVersion` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نسخ هی سرویس صندوق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.items[].fund.fundRiskLevel` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | سطح ریسک صندو ق | Investment-Service-Reference.pdf؛ صفحه 16؛ جدول 2 |
| `$.data.pageNumber` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی صفح ه | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.pageSize` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد رکورد در هر صفحه | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.totalPageCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل صفح هها | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.totalItemCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل رکوردها | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.hasNextPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وجود صفح هی بعد | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.hasPreviousPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وجود صفح هی قبل | Investment-Service-Reference.pdf؛ صفحه 14؛ جدول 3 |
| `$.data.isFirstPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | صفح هی اول بودن | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 1 |
| `$.data.isLastPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | صفح هی آخر بود ن | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 1 |
| `$.data.firstItemOnPage` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | ردیف اولین رکورد صفح ه | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 1 |
| `$.data.lastItemOnPage` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | ردیف آخرین رکورد صفح ه | Investment-Service-Reference.pdf؛ صفحه 15؛ جدول 1 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- شروع شماره صفحه، تقویم/فرمت تاریخ، enumهای stateKey/typeKey و دامنه مرتب‌سازی در سند کامل نیست. صفحه‌بندی از ۱، ISO میلادی و دامنه‌های معتبر شبیه‌ساز سیاست محلی‌اند.
- نوع Issuance/Redemption و فقط وضعیت Pending؛ صفحه یک‌مبنا، تاریخ ISO میلادی و جهت asc/desc سیاست محلی است.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 13، 14، 15، 16، 17
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_investment_appeals`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-get_investment_turnover"></a>

### API 102 — گردش حساب سرمایه‌گذار در صندوق

شناسه قرارداد: `get_investment_turnover`

گردش حساب مشتری در صندوق سرمایه‌گذاری را با فیلترها و صفحه‌بندی بازیابی می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/TurnoverAccount` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** fundSeoRegisterNo شناخته‌شده و متعلق به دسترسی مشتری باشد؛ pageNumber از 1، pageSize بین 1 و 100 و تاریخ ISO میلادی است. basketId فقط در صورت داشتن زمینه متناظر استفاده شود.

**رفتار و اثر بر وضعیت:** گردش مصنوعی صندوق مشتری را با basketId و بازه تاریخ فیلتر و صفحه‌بندی می‌کند؛ تسویه ابطال یا صدور نهایی به دفتر اضافه نمی‌شود.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["fundSeoRegisterNo", "fromDate", "toDate", "pageNumber", "pageSize"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.fundSeoRegisterNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 1 |
| `$.fromDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ابتدای بازه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 1 |
| `$.toDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | انتهای بازه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 1 |
| `$.pageNumber` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی صفح ه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 1 |
| `$.pageSize` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد رکورد در هر صفحه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 1 |
| `$.basketId` | اصلی | `integer \| null` | خیر | بله | در schema قید بیشتری ثبت نشده | شناس هی سبد؛ اختیاری | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 1 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 17, 18, 19 |
| `$.data.items` | اصلی | `array<object> \| null` | بله | بله | در schema قید بیشتری ثبت نشده | لیست تراکن شها (طبق جدول TurnoverAccountDetailViewModel ) | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.items[]` | `anyOf[1]` | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | لیست تراکن شها (طبق جدول TurnoverAccountDetailViewModel ) | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3؛ نام جدول: items |
| `$.data.items[].voucherDate` | `anyOf[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ سند | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.items[].description` | `anyOf[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شرح تراکنش | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.items[].debitor` | `anyOf[1]` | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ بدهکار (ریال) | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.items[].creditor` | `anyOf[1]` | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ بستانکار (ریال) | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.items[].accountBalance` | `anyOf[1]` | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | ماندهی حساب (ریال) | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.items[].basketId` | `anyOf[1]` | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی سبد | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.items[].basketName` | `anyOf[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام سبد | Investment-Service-Reference.pdf؛ صفحه 19؛ جدول 1 |
| `$.data.pageNumber` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی صفح ه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.pageSize` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد رکورد در هر صفحه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.totalPageCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل صفح هها | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.totalItemCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل رکوردها | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.hasNextPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وجود صفح هی بعد | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.hasPreviousPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وجود صفح هی قبل | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.isFirstPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | صفح هی اول بودن | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.isLastPage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | صفح هی آخر بود ن | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.firstItemOnPage` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | ردیف اولین رکورد صفح ه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |
| `$.data.lastItemOnPage` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | ردیف آخرین رکورد صفح ه | Investment-Service-Reference.pdf؛ صفحه 18؛ جدول 3 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- شروع شماره صفحه، تقویم/فرمت تاریخ، enumهای stateKey/typeKey و دامنه مرتب‌سازی در سند کامل نیست. صفحه‌بندی از ۱، ISO میلادی و دامنه‌های معتبر شبیه‌ساز سیاست محلی‌اند.
- صفحه یک‌مبنا و تاریخ ISO میلادی سیاست محلی است؛ گردش پس از تسویه ابطال مدل نشده است.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 17، 18، 19
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_investment_turnover`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-get_investor_info"></a>

### API 103 — اطلاعات هویتی و بانکی سرمایه‌گذار

شناسه قرارداد: `get_investor_info`

اطلاعات هویتی و بانکی سرمایه‌گذار و وضعیت واحدهای او در صندوق مربوط را دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/GetInvestorInfo` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** fundSeoRegisterNoList از صندوق‌های مجاز و تأییدشده مشتری انتخاب شود؛ برخی مشخصات شخصی/شعبه نمونه ثابت‌اند.

**رفتار و اثر بر وضعیت:** مشخصات سرمایه‌گذار و موقعیت دارایی را از مشتری و صندوق مصنوعی می‌سازد؛ برخی جزئیات شخصی/شعبه ثابت نمونه‌اند.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["fundSeoRegisterNoList"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.fundSeoRegisterNoList` | اصلی | `array<string>` | بله | خیر | در schema قید بیشتری ثبت نشده | لیست شناس هی صندو قها | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 2 |
| `$.fundSeoRegisterNoList[]` | اصلی | `string` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | لیست شناسه‌ی صندو قها | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 2؛ نام جدول: fundSeoRegisterNoList |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `array<object>` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 19, 20, 21, 22 |
| `$.data[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 19, 20, 21, 22 |
| `$.data[].firstName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].lastName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام خانوادگی | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].companyName` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام شرکت (سرمایهگذار حقوقی) | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].phoneNumber` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شمارهی تلفن | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].address` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدر س | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].remainingUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحدهای باقیمانده | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].guaranteeCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحدهای وثیقهشده | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].remainingWithGuarantee` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | واحدهای باقیمانده با احتساب وثیق ه | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].remainingWithGuaranteeAndRequest` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | واحدهای باقیمانده با احتساب وثیقه و درخواس تهای باز | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].remainingAmount` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | ارزش واحدهای باقیمانده (ریال) | Investment-Service-Reference.pdf؛ صفحه 20؛ جدول 4 |
| `$.data[].totalRequestCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل درخواس تها | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].requestForCancellationCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد درخواس تهای ابطال | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].requestForIssuanceCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد درخواس تهای صدور | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].requestForTransferCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد درخواس تهای انتقال | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].cancelRequestInWaitCount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحدهای در انتظار ابطال | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].userName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام کاربری | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].fatherName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام پدر | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].sex` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | جنسی ت | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].idCardNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی شناسنامه | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].cardPlace` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | محل صدور شناسنامه | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].nationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].birthDay` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ تولد | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].tel` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تلفن ثابت | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].fax` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | فکس | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].mobile` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی موبایل | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].rmail` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ایمی ل | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].postalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد پستی | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].reInvest` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | فعال بودن سرمایهگذاری مجدد سود | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].reInvestPercent` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | درصد سرمایهگذاری مجدد سود | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].internetRequestPermission` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | مجاز بودن ثبت درخواست اینترنتی | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].fundSeoRegisterNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].bankBranchId` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | شناس هی شعبهی بانک | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].isFromSejam` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | دریافت اطالعات سرمایهگذار از سجام | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].bankAccountType` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع حساب بانکی | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].accountNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی حساب | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].iban` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی شبا | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].bankName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام بانک | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].bankCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد بانک | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].bankBranchName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام شعبه | Investment-Service-Reference.pdf؛ صفحه 21؛ جدول 1 |
| `$.data[].bankBranchCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد شعبه | Investment-Service-Reference.pdf؛ صفحه 22؛ جدول 1 |
| `$.data[].bankLocation` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | محل شعبه | Investment-Service-Reference.pdf؛ صفحه 22؛ جدول 1 |
| `$.data[].bankAccounts` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | لیست حسا بهای بانکی سرمایهگذار | Investment-Service-Reference.pdf؛ صفحه 22؛ جدول 1 |
| `$.data[].bankAccounts[]` | اصلی | `object` | وابسته به ساختار والد | خیر | در schema قید بیشتری ثبت نشده | لیست حسا بهای بانکی سرمایهگذار | Investment-Service-Reference.pdf؛ صفحه 22؛ جدول 1؛ نام جدول: bankAccounts |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- تعدادی از فیلدهای فرعی با default_value از قرارداد پر می‌شوند؛ صحیح بودن شکل خروجی اثبات محاسبه معنایی همه فیلدها نیست.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 19، 20، 21، 22
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_investor_info`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-validate_investment_request"></a>

### API 104 — اعتبارسنجی درخواست صدور یا ابطال

شناسه قرارداد: `validate_investment_request`

درخواست صدور یا ابطال را بر اساس صندوق، نوع و مبلغ ریالی بررسی می‌کند؛ مرحله ثبت ابطال تعداد واحد می‌گیرد و رابطه آن‌ها در سند کامل نیست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/ValidateInvestmentRequest` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** صندوق فعال، تأیید سجام، زمان مجاز، نوع درخواست و مبلغ/دارایی کافی باشد؛ requestAmount مبلغ ریالی است. اعتبارسنجی برای همان نشست و تنظیمات صندوق نگهداری می‌شود.

**رفتار و اثر بر وضعیت:** زمان مجاز، نوع درخواست، محدودیت واحد/مبلغ و دارایی آزاد را بررسی و اعتبارسنجی ۱۲۰ثانیه‌ای مقید به نشست و تنظیمات صندوق ذخیره می‌کند.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["fundSeoRegisterNo", "requestAmount", "investmentRequestType"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.fundSeoRegisterNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 23؛ جدول 1 |
| `$.requestAmount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ درخواست (ریال ) | Investment-Service-Reference.pdf؛ صفحه 23؛ جدول 1 |
| `$.investmentRequestType` | اصلی | `integer enum [1, 2]` | بله | خیر | enum=[1,2] | EnumInvestmentRequestTypeEnum ؛-نوع درخواست Redemption Issuance (۱) یا (۲) | Investment-Service-Reference.pdf؛ صفحه 23؛ جدول 1 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 22, 23 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- اعتبارسنجی سرمایه‌گذاری مبلغ ریالی و ثبت ابطال تعداد واحد می‌گیرد؛ توکن اتصال این دو در سند نیست. اعتبارسنجی موقت، رزرو واحد و درخواست pending رفتار محلی است؛ تسویه واقعی استنباط نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 22، 23
- قرارداد اجرایی: `contracts/operations.json`، ردیف `validate_investment_request`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-register_investment_redemption"></a>

### API 105 — ثبت درخواست ابطال واحدهای صندوق

شناسه قرارداد: `register_investment_redemption`

درخواست ابطال تعداد مشخصی واحد صندوق را ثبت می‌کند؛ ثبت درخواست به‌تنهایی معادل پرداخت وجه تسویه‌شده نیست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/RegisterRedemption` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** اعتبارسنجی تازه ابطال برای همین نشست و صندوق انجام شده باشد؛ count تعداد واحد و دارایی آزاد کافی باشد. پس از موفقیت درخواست Pending است.

**رفتار و اثر بر وضعیت:** اعتبارسنجی تازه و تعداد واحد را بررسی و واحدها را رزرو می‌کند؛ درخواست Pending ثبت می‌شود و پرداخت وجه/تسویه NAV مدل نشده است.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["count", "fundSeoRegisterNo"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.count` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد واحد درخواستی برای ابطا ل | Investment-Service-Reference.pdf؛ صفحه 24؛ جدول 3 |
| `$.fundSeoRegisterNo` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 24؛ جدول 3 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 24, 25 |
| `$.data.requestId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی درخواست ابطال (شمارهی پیگیری) | Investment-Service-Reference.pdf؛ صفحه 24؛ جدول 5 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.
- اعتبارسنجی سرمایه‌گذاری مبلغ ریالی و ثبت ابطال تعداد واحد می‌گیرد؛ توکن اتصال این دو در سند نیست. اعتبارسنجی موقت، رزرو واحد و درخواست pending رفتار محلی است؛ تسویه واقعی استنباط نمی‌شود.
- فقط رزرو واحد/درخواست Pending؛ پایان فرایند پرداخت و NAV در شبیه‌ساز وجود ندارد.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 24، 25
- قرارداد اجرایی: `contracts/operations.json`، ردیف `register_investment_redemption`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="op-get_investment_fund_details"></a>

### API 106 — جزئیات صندوق با کد ثبت

شناسه قرارداد: `get_investment_fund_details`

جزئیات صندوق را با کد ثبت صندوق دریافت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Investment/GetFundDetails` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** fundRegisterCode صحیح صندوق را بفرستید؛ id صندوق جانشین خودکار این کد نیست.

**رفتار و اثر بر وضعیت:** صندوق مصنوعی را با fundRegisterCode می‌یابد؛ id به جای این کد پذیرفته نمی‌شود.

**خطاهای محتمل محلی:** تأیید سجام انجام‌نشده، صندوق نامعتبر، صفحه/فیلتر نامعتبر، خارج بودن از زمان مجاز، اعتبارسنجی منقضی یا دارایی آزاد ناکافی؛ موارد مرتبط با همان عملیات اجرا می‌شوند. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["fundRegisterCode"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.fundRegisterCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | fundRegisterCode کد ثبت صندوق ( خروجی GetActiveInvestmentFunds ) | Investment-Service-Reference.pdf؛ صفحه 25؛ جدول 4 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 25, 26 |
| `$.data.id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی صندوق | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.fundRegisterCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | GetFundDetails کد ثبت صندوق؛ ورودی | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.fundName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نام صندوق | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.minimumCapitalUnit` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | حداقل واحد سرمایهگذاری | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.liquidityGurantor1` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ضامن نقدشوندگی اول | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.liquidityGurantor2` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ضامن نقدشوندگی دوم | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.guaranteeRate` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | نرخ تضمی ن | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.marketMaker` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | بازارگردا ن | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.profitGurantor` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ضامن سود | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.dailyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده روزانه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.weeklyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده هفتگی (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.monthlyReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ماهانه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.overallReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده از ابتدای فعالیت (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.quarterReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده سهماهه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.annualReturn` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ساالنه (درصد) | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.profitPeriod` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | دورهی پرداخت سود | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.continuousProfit` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | سود مستم ر | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.maximumCapitalUnit` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | حداکثر واحد سرمایهگذاری | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.issuanceWage` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | کارمزد صدور | Investment-Service-Reference.pdf؛ صفحه 8؛ جدول 2 |
| `$.data.redemtionWage` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | کارمزد ابطال | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.semiYearly` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | بازده ششماهه (درصد) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.profitDay` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | روز پرداخت سو د | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.fundTypeTitle` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.managerName` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.investmentManager` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر سرمایهگذاری | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.auditor` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حسابر س | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.custodian` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | متولی | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.registrationManager` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مدیر ثبت | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.publishDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ انتشار اطالعات | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.remainedUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | واحدهای باقیماندهی قابل صدور | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.startDate` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ شروع فعالیت صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.redemption` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | قیمت ابطال هر واحد (ریال) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.issuance` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | قیمت صدور هر واحد (ریال) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.nav` | اصلی | `object` | بله | خیر | additionalProperties=false | NavModel NAV آخرین اطالعات (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.nav.date` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV تاریخ | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.localDate` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | NAV تاریخ شمسی | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.cancelNav` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV ابطال (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.subscriptionNav` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV صدور (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.statisticNav` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | NAV آماری (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.totalNetAssetValue` | اصلی | `number` | بله | خیر | در schema قید بیشتری ثبت نشده | ارزش خالص کل داراییهای صندوق (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.totalUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل واحدها | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.totalInvestor` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد سرمایهگذارا ن | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.totalCancelUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل واحدهای ابطالشده | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.totalSubscriptionUnit` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | تعداد کل واحدهای صادرشده | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 2 |
| `$.data.nav.groupId` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی گروه | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 1 |
| `$.data.nav.groupName` | اصلی | `object \| null` | بله | بله | در schema قید بیشتری ثبت نشده | نام گروه | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 1 |
| `$.data.setting` | اصلی | `object` | بله | خیر | additionalProperties=false | تنظیمات صدور و ابطال (طبق جدول InvestmentFundSettingViewModel ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.setting.startTimeIssuance` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت شروع ثبت درخواست صدور با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.endTimeIssuance` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت پایان ثبت درخواست صدور با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.startTimeRedemption` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت شروع ثبت درخواست ابطال با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.endTimeRedemption` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت پایان ثبت درخواست ابطال با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.activeDaysOfWeek` | اصلی | `array<integer enum [0, 1, 2, 3, 4, 5, 6]>` | بله | خیر | در schema قید بیشتری ثبت نشده | روزهای فعال صندوق در هفته؛ یکشنبه=0 تا شنبه=6. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.activeDaysOfWeek[]` | اصلی | `integer enum [0, 1, 2, 3, 4, 5, 6]` | وابسته به ساختار والد | خیر | enum=[0,1,2,3,4,5,6] | 6 0 شنبه)= یکشنبه تا =روزهای فعال صندوق در هفته ( | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1؛ نام جدول: activeDaysOfWeek |
| `$.data.setting.minIssuanceAsset` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | حداقل تعداد واحد صدور | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.maxIssuanceAsset` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | حداکثر تعداد واحد قابل صدور | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.minRedemptionAsset` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | حداقل تعداد واحد ابطال | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.maxRedemptionAsset` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | حداکثر تعداد واحد قابل ابطال | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.maxPayPerIssuanceRequest` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | سقف مبلغ پرداخت در هر درخواست صدور (ریال) | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.updateTime` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | ساعت به‌روزرسانی قیمت صدور و ابطال با قالب HH:mm:ss. | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.minimumAssets` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | حداقل دارایی | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.annualReturn` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | بازده سالانه | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.setting.checkMinimumAssets` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | بررسی شدن حداقل دارایی | Investment-Service-Reference.pdf؛ صفحه 10؛ جدول 1 |
| `$.data.wageSettings` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | WageSettingModel لیست کارمزدها (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.wageSettings[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | WageSettingModel لیست کارمزدها (طبق جدول ) | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1؛ نام جدول: wageSettings |
| `$.data.wageSettings[].name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | عنوان کارمزد | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.wageSettings[].value` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | مقدار کارمزد | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.wageSettings[].description` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات کارمزد | Investment-Service-Reference.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.fileAddressStatute` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس فایل اساسنامهی صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.fileAddressOmid` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس فایل امیدنامهی صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.descriptionIssuance` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات صدو ر | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.descriptionRedemption` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توضیحات ابطال | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.contactUs` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | اطالعات تماس صندوق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |
| `$.data.iconUrl` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس آیکون صندو ق | Investment-Service-Reference.pdf؛ صفحه 9؛ جدول 1 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- بعضی objectهای nullable و اجزای bankAccounts هیچ مدل داخلی ندارند؛ فهرست فیلدهای درونی آن‌ها قابل استنتاج قطعی نیست.
- رابطه id/fundRegisterCode/fundSeoRegisterNo رسماً تعریف نشده است. همچنین remainingWithGuaranteeAndRequest در Profile ارزش دارایی و در InvestorInfo تعداد واحد است؛ این دو معنا نباید ادغام شوند.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 25، 26
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_investment_fund_details`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/investment.py`، تابع `dispatch`.

---

<a id="group-vehicles"></a>

## ۱۰. پلاک خودرو، خلافی ذخیره‌شده و عوارض جاده‌ای

ثبت/ویرایش/حذف پلاک، فهرست شخصی مشتری را تغییر می‌دهد. `GetDetail` آخرین جزئیات ذخیره‌شده را می‌خواند و استعلام تازه خلافی ایجاد نمی‌کند. استعلام عوارض فقط برای رشته پلاک دارای داده صریح عوارض در fixture همان مشتری پاسخ داده می‌شود. افزودن پلاک به‌تنهایی سابقه جریمه یا عوارض تولید نمی‌کند. چهار ارجاع ناقص خلافی در [یادداشت قراردادها](#unresolved-routes) جدا آمده‌اند و endpoint اجرایی این بسته نیستند.

<a id="op-add_car_plate"></a>

### API 107 — ثبت پلاک خودرو

شناسه قرارداد: `add_car_plate`

پلاک خودرو و مشخصات مالک را در فهرست شخصی مشتری ثبت می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/extradata/v2/CarPlateNumber/Add` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** اجزای پلاک معتبر و پلاک تکراری نباشد؛ هویت مالک مطابق قالب ورودی باشد. این کار جزئیات جریمه تازه تولید نمی‌کند.

**رفتار و اثر بر وضعیت:** ساختار بخش‌های پلاک و عدم تکرار را کنترل و پلاک را در فهرست شخصی مشتری ذخیره می‌کند.

**خطاهای محتمل محلی:** پلاک یا شناسه نامعتبر/تکراری، عدم مالکیت رکورد، query نادرست یا نبود داده صریح عوارض برای پلاک. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["left", "alphabet", "mid", "right", "name", "ownerNationalCode", "ownerPhoneNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.left` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | دو رقم سمت چپ پلاک | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |
| `$.alphabet` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حرف پالک | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |
| `$.mid` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | سه رقم وسط پلاک | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |
| `$.right` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | کد ایران (دو رقم سمت راست پلاک) | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |
| `$.name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | )»خودروی شخصی«نام دلخواه پلاک (مثالً | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |
| `$.ownerNationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مالک خودرو | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |
| `$.ownerPhoneNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی موبایل مالک خودرو | عوارض جاده ای.pdf؛ صفحه 5؛ جدول 2 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `boolean` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 5, 6 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- نحوه ساخت رشته فشرده plateNumber تعریف نشده است. lastDateInquiry در فهرست datetime/string و در جزئیات long nullable است؛ fixture پلاک و زمان ثانیه‌ای سیاست محلی‌اند.
- چهار ارجاع سرویس خلافی فقط در جدول خلاصه یا توضیح جریان آمده‌اند و schema کامل ندارند؛ در شبیه‌ساز endpoint ساختگی برای آن‌ها ایجاد نشده است.

#### منابع اصلی و محل قرارداد

- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 5، 6
- قرارداد اجرایی: `contracts/operations.json`، ردیف `add_car_plate`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/vehicles.py`، تابع `dispatch`.

---

<a id="op-update_car_plate"></a>

### API 108 — ویرایش پلاک خودرو

شناسه قرارداد: `update_car_plate`

عنوان، پلاک یا مشخصات مالک ردیف ذخیره‌شده خودرو را طبق ورودی ویرایش می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `PUT http://192.168.250.199:7060/extradata/v2/CarPlateNumber/Update` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** id پلاک متعلق به مشتری باشد؛ تغییر پلاک/مالک جزئیات قبلی جریمه را پاک می‌کند.

**رفتار و اثر بر وضعیت:** پلاک متعلق به مشتری را تغییر می‌دهد؛ با تغییر پلاک/مالک، جزئیات قبلی جریمه پاک می‌شود.

**خطاهای محتمل محلی:** پلاک یا شناسه نامعتبر/تکراری، عدم مالکیت رکورد، query نادرست یا نبود داده صریح عوارض برای پلاک. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["id", "left", "alphabet", "mid", "right", "name", "ownerNationalCode", "ownerPhoneNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | GetList id شناس هی پالک ( خروجی ) | عوارض جاده ای.pdf؛ صفحه 6؛ جدول 4 |
| `$.left` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | دو رقم سمت چپ پلاک | عوارض جاده ای.pdf؛ صفحه 6؛ جدول 4 |
| `$.alphabet` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حرف پالک | عوارض جاده ای.pdf؛ صفحه 6؛ جدول 4 |
| `$.mid` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | سه رقم وسط پلاک | عوارض جاده ای.pdf؛ صفحه 7؛ جدول 1 |
| `$.right` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | کد ایران (دو رقم سمت راست پلاک) | عوارض جاده ای.pdf؛ صفحه 7؛ جدول 1 |
| `$.name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | )»خودروی شخصی«نام دلخواه پلاک (مثالً | عوارض جاده ای.pdf؛ صفحه 7؛ جدول 1 |
| `$.ownerNationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مالک خودرو | عوارض جاده ای.pdf؛ صفحه 7؛ جدول 1 |
| `$.ownerPhoneNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی موبایل مالک خودرو | عوارض جاده ای.pdf؛ صفحه 7؛ جدول 1 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `boolean` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 6, 7 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- نحوه ساخت رشته فشرده plateNumber تعریف نشده است. lastDateInquiry در فهرست datetime/string و در جزئیات long nullable است؛ fixture پلاک و زمان ثانیه‌ای سیاست محلی‌اند.
- چهار ارجاع سرویس خلافی فقط در جدول خلاصه یا توضیح جریان آمده‌اند و schema کامل ندارند؛ در شبیه‌ساز endpoint ساختگی برای آن‌ها ایجاد نشده است.

#### منابع اصلی و محل قرارداد

- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 6، 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `update_car_plate`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/vehicles.py`، تابع `dispatch`.

---

<a id="op-get_car_plates"></a>

### API 109 — فهرست پلاک‌های ثبت‌شدهٔ کاربر

شناسه قرارداد: `get_car_plates`

فهرست پلاک‌های ثبت‌شده متعلق به کاربر را برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/extradata/v2/CarPlateNumber/GetList` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** نشست بانکی معتبر؛ فهرست شخصی مشتری خوانده می‌شود.

**رفتار و اثر بر وضعیت:** پلاک‌های ذخیره‌شده مشتری را با جزئیات آخرین استعلام موجود برمی‌گرداند.

**خطاهای محتمل محلی:** پلاک یا شناسه نامعتبر/تکراری، عدم مالکیت رکورد، query نادرست یا نبود داده صریح عوارض برای پلاک. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `array<object>` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | در schema قید بیشتری ثبت نشده | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 7, 8 |
| `$.data[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 7, 8 |
| `$.data[].id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی پالک | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].left` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | دو رقم سمت چپ پلاک | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].alphabet` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حرف پالک | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].mid` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | سه رقم وسط پلاک | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].right` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | کد ایران (دو رقم سمت راست پلاک) | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | )»خودروی شخصی«نام دلخواه پلاک (مثالً | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].ownerNationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مالک خودرو | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].ownerPhoneNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی موبایل مالک خودرو | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].isPaid` | اصلی | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پرداخت شدن کل جریمهها | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].lastDateInquiry` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | زمان آخرین استعال م | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].dayLastInquiry` | اصلی | `integer \| null` | بله | بله | در schema قید بیشتری ثبت نشده | تعداد روزهای گذشته از آخرین استعالم | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |
| `$.data[].totalAmount` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مجموع مبلغ جریم هها (ریال) | عوارض جاده ای.pdf؛ صفحه 8؛ جدول 2 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- نحوه ساخت رشته فشرده plateNumber تعریف نشده است. lastDateInquiry در فهرست datetime/string و در جزئیات long nullable است؛ fixture پلاک و زمان ثانیه‌ای سیاست محلی‌اند.
- چهار ارجاع سرویس خلافی فقط در جدول خلاصه یا توضیح جریان آمده‌اند و schema کامل ندارند؛ در شبیه‌ساز endpoint ساختگی برای آن‌ها ایجاد نشده است.

#### منابع اصلی و محل قرارداد

- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 7، 8
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_car_plates`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/vehicles.py`، تابع `dispatch`.

---

<a id="op-delete_car_plate"></a>

### API 110 — حذف پلاک ثبت‌شدهٔ کاربر

شناسه قرارداد: `delete_car_plate`

پلاک ذخیره‌شده متعلق به کاربر را از فهرست او حذف می‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `DELETE http://192.168.250.199:7060/extradata/v2/CarPlateNumber/Delete` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** id پلاک متعلق به مشتری باشد؛ این عمل رکورد محلی پلاک را حذف می‌کند.

**رفتار و اثر بر وضعیت:** پلاک ذخیره‌شده متعلق به مشتری را حذف می‌کند.

**خطاهای محتمل محلی:** پلاک یا شناسه نامعتبر/تکراری، عدم مالکیت رکورد، query نادرست یا نبود داده صریح عوارض برای پلاک. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["id"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | GetList id شناس هی پالک ( خروجی ) | عوارض جاده ای.pdf؛ صفحه 9؛ جدول 2 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 9 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- نحوه ساخت رشته فشرده plateNumber تعریف نشده است. lastDateInquiry در فهرست datetime/string و در جزئیات long nullable است؛ fixture پلاک و زمان ثانیه‌ای سیاست محلی‌اند.
- چهار ارجاع سرویس خلافی فقط در جدول خلاصه یا توضیح جریان آمده‌اند و schema کامل ندارند؛ در شبیه‌ساز endpoint ساختگی برای آن‌ها ایجاد نشده است.

#### منابع اصلی و محل قرارداد

- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 9
- قرارداد اجرایی: `contracts/operations.json`، ردیف `delete_car_plate`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/vehicles.py`، تابع `dispatch`.

---

<a id="op-get_car_plate_detail"></a>

### API 111 — جزئیات پلاک و آخرین جرایم

شناسه قرارداد: `get_car_plate_detail`

جزئیات پلاک و آخرین جرایم ثبت‌شده را با id موجود در query دریافت می‌کند؛ این API جایگزین ایجاد استعلام جدید خلافی نیست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/extradata/v2/CarPlateNumber/GetDetail` |
| محل ورودی | پارامتر query؛ بدنه GET ممنوع است. مقادیر query به صورت رشته منتقل می‌شوند. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** id پلاک متعلق به مشتری در query ارسال شود؛ بدنه GET مجاز نیست. جزئیات فقط از داده ذخیره‌شده می‌آیند.

**رفتار و اثر بر وضعیت:** جزئیات ذخیره‌شده پلاک مشتری را می‌خواند؛ بدون endpoint استعلام جریمه، داده جدیدی از پلیس تولید نمی‌شود.

**خطاهای محتمل محلی:** پلاک یا شناسه نامعتبر/تکراری، عدم مالکیت رکورد، query نادرست یا نبود داده صریح عوارض برای پلاک. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["id"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.id` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | GetList id شناس هی پالک ( خروجی ) | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 2 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 10, 11 |
| `$.data.left` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | دو رقم سمت چپ پلاک | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.alphabet` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | حرف پالک | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.mid` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | سه رقم وسط پلاک | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.right` | اصلی | `integer` | بله | خیر | minimum=-32768؛ maximum=32767 | کد ایران (دو رقم سمت راست پلاک) | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.name` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | )»خودروی شخصی«نام دلخواه پلاک (مثالً | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.ownerNationalCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد ملی مالک خودرو | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.ownerPhoneNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی موبایل مالک خودرو | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.items` | اصلی | `array<object>` | بله | خیر | در schema قید بیشتری ثبت نشده | لیست جریم هها (طبق جدول CarPlateNumberInquiryDetailItem ) | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4 |
| `$.data.items[]` | اصلی | `object` | وابسته به ساختار والد | خیر | additionalProperties=false | لیست جریم هها (طبق جدول CarPlateNumberInquiryDetailItem ) | عوارض جاده ای.pdf؛ صفحه 10؛ جدول 4؛ نام جدول: items |
| `$.data.items[].amount` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | مبلغ جریمه (ریال) | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].billID` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی قبض جریمه | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].city` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شهر محل تخلف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].dateTime` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | تاریخ و ساعت تخلف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].delivery` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نحوهی ثبت یا ابالغ تخلف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].hasImage` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وجود تصویر تخل ف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].location` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | محل تخلف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].officerIdentificationCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد شناسایی مأمور | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].paymentID` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه‌ی پرداخت جریمه | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].serialNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شمارهی سریال جریم ه | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].type` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع تخلف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].typeCode` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | کد نوع تخلف | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].uniqueID` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی یکتای جریمه | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.items[].isPaid` | اصلی | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پرداخت شدن جریمه | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 2 |
| `$.data.isPaid` | اصلی | `boolean \| null` | بله | بله | در schema قید بیشتری ثبت نشده | پرداخت شدن کل جریمهها | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 1 |
| `$.data.lastDateInquiry` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | UnixTimestamp زمان آخرین استعالم ( ) | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 1 |
| `$.data.totalAmount` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | مجموع مبلغ جریم هها (ریال) | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 1 |
| `$.data.billID` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی قبض کل جریمهها | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 1 |
| `$.data.paymentID` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناس هی پرداخت کل جریمهها | عوارض جاده ای.pdf؛ صفحه 11؛ جدول 1 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- nationalCode در GetSejamToken و id در GetDetail پارامتر query هستند؛ آن‌ها را در بدنه GET ارسال نکنید.
- نحوه ساخت رشته فشرده plateNumber تعریف نشده است. lastDateInquiry در فهرست datetime/string و در جزئیات long nullable است؛ fixture پلاک و زمان ثانیه‌ای سیاست محلی‌اند.
- چهار ارجاع سرویس خلافی فقط در جدول خلاصه یا توضیح جریان آمده‌اند و schema کامل ندارند؛ در شبیه‌ساز endpoint ساختگی برای آن‌ها ایجاد نشده است.
- فهرست جریمه‌ها بعد از افزودن پلاک خالی است؛ endpoint دریافت جریمه در سند ناقص و در این بسته غایب است.

#### منابع اصلی و محل قرارداد

- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 10، 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_car_plate_detail`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/vehicles.py`، تابع `dispatch`.

---

<a id="op-inquiry_freeway_tolls"></a>

### API 112 — استعلام عوارض جاده‌ای

شناسه قرارداد: `inquiry_freeway_tolls`

عوارض جاده‌ای پلاک را استعلام می‌کند و جمع بدهی، وضعیت قفل پلیس، زمان و شناسه استعلام را برمی‌گرداند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/vas/v2/Bill/FreeWayTollsInquiry` |
| محل ورودی | JSON ساده در بدنه؛ encryptedKey/encryptedData ارسال نشود. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** plateNumber یا شاخه جایگزین PlateNumber باید رشته دقیق پلاک دارای داده عوارض fixture مشتری باشد؛ هر دو نام را با هم نفرستید.

**رفتار و اثر بر وضعیت:** فقط رشته پلاک دارای داده صریح عوارض در fixture همان مشتری را می‌پذیرد و استعلام پنج‌دقیقه‌ای می‌سازد.

**خطاهای محتمل محلی:** پلاک یا شناسه نامعتبر/تکراری، عدم مالکیت رکورد، query نادرست یا نبود داده صریح عوارض برای پلاک. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["plateNumber"], "additionalProperties": false}`
- جایگزین request_schema_alternatives[1]: `{"type": "object", "required": ["PlateNumber"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.plateNumber` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | پالک نام در جدول سند: PlateNumber؛ نام مصرفی این schema: plateNumber. | عوارض جاده ای.pdf؛ صفحه 12؛ جدول 2 |
| `$.PlateNumber` | `request_schema_alternatives[1]` | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | پالک | عوارض جاده ای.pdf؛ صفحه 12؛ جدول 2 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | عوارض جاده ای.pdf؛ صفحات 12, 13 |
| `$.data.TotalBill` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | جمع مبلغ عوارض اعلام‌شده. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | عوارض جاده ای.pdf؛ صفحه 13؛ جدول 1 |
| `$.data.LockedByPolice` | اصلی | `boolean` | بله | خیر | در schema قید بیشتری ثبت نشده | وضعیت قفل/محدودیت پلیس طبق پاسخ سرویس. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | عوارض جاده ای.pdf؛ صفحه 13؛ جدول 1 |
| `$.data.Date` | اصلی | `integer \| null` | بله | بله | anyOf[1].minimum=-9223372036854775808؛ anyOf[1].maximum=9223372036854775807 | زمان/تاریخ نتیجه استعلام طبق نوع سند. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | عوارض جاده ای.pdf؛ صفحه 13؛ جدول 1 |
| `$.data.InqueryId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه استعلام با املای عین سند. شرح جدول منبع با نام/نوع فیلد ناسازگار و ظاهراً کپی‌شده است؛ این شرح، تفسیر فنیِ نام و رفتار محلی است. [شرح فنی؛ شرح جدول منبع ناسازگار است] | عوارض جاده ای.pdf؛ صفحه 13؛ جدول 1 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- جدول درخواست عوارض PlateNumber و نمونه plateNumber دارد. کلیدهای پاسخ TotalBill/LockedByPolice/Date/InqueryId عین سند دارای حرف بزرگ‌اند.
- جدول اختصاصی استعلام عوارض چهار فیلد دارد اما توضیحات کپی‌شده به GetDetail اشاره می‌کند. رابطه InqueryId با InqueryFreeWayTollId نیز روشن نیست.
- نحوه ساخت رشته فشرده plateNumber تعریف نشده است. lastDateInquiry در فهرست datetime/string و در جزئیات long nullable است؛ fixture پلاک و زمان ثانیه‌ای سیاست محلی‌اند.
- فقط رشته پلاک از پیش تعیین‌شده fixture؛ AddCarPlate به تنهایی داده عوارض تولید نمی‌کند.

#### منابع اصلی و محل قرارداد

- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 12، 13
- قرارداد اجرایی: `contracts/operations.json`، ردیف `inquiry_freeway_tolls`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/vehicles.py`، تابع `dispatch`.

---

<a id="group-payment"></a>

## ۱۱. تولید لینک پرداخت

مدل بانک برای `serviceType`، نحوه دریافت `paymentToken` و ارتباط شناسه‌ها کامل نیست. پیش‌فرض این بسته `unconfirmed` است و درخواست معتبر به پاسخ 409 می‌رسد. پروفایل صریح آزمایشی فقط URL غیرواقعی تولید می‌کند؛ تولید URL و موفقیت پاسخ، به معنی برداشت یا تسویه نیست.

<a id="op-generate_payment_url"></a>

### API 113 — تولید لینک درگاه پرداخت برای خدمت مشخص

شناسه قرارداد: `generate_payment_url`

لینک درگاه پرداخت برای خدمت و مبلغ مشخص تولید می‌کند. serviceType و نحوه اخذ و اتصال paymentToken در اسناد موجود کامل نیست و موفقیت این مرحله اثبات پرداخت نیست.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `POST http://192.168.250.199:7060/Payment/v3/Payment/GeneratePaymentUrl` |
| محل ورودی | JSON پس از رمزگشایی؛ روی شبکه encryptedKey/encryptedData. فیلدهای جدول ورودی داخل متن رمز‌شده قرار می‌گیرند. |
| رمزنگاری payload | بله؛ درخواست hybrid و پاسخ encryptedData مطابق پروفایل محلی |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>`؛ `Content-Type: application/json` برای بدنه JSON |
| نشست بانکی LoginUM | لازم؛ پس از GetToken با همان هویت وارد شوید |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** در حالت پیش‌فرض unconfirmed عملیات 409 می‌دهد. در حالت آزمایشی صریح، paymentToken معتبر fixture و serviceType/payId/amount مطابق grant مصنوعی لازم‌اند؛ extraData طبق جدول مستند string است.

**رفتار و اثر بر وضعیت:** به‌صورت پیش‌فرض 409 می‌دهد؛ با پروفایل صریح و توکن fixture فقط URL غیرواقعی پرداخت و وضعیت URL_ONLY_NOT_PAID می‌سازد، بدون برداشت یا تسویه.

**خطاهای محتمل محلی:** 409 در پروفایل unconfirmed؛ در پروفایل آزمایشی، grant/توکن منقضی یا نامنطبق، serviceType/payId/مبلغ ناسازگار یا مدل extraData نامعتبر. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": ["paymentToken", "serviceType", "payId", "amount", "extraData"], "additionalProperties": false}`

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.paymentToken` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | توکن پرداخت امید بانک | Investment-Service-Reference.pdf؛ صفحه 27؛ جدول 2 |
| `$.serviceType` | اصلی | `integer` | بله | خیر | در schema قید بیشتری ثبت نشده | نوع خدمت درگاه مشترک. سند سرمایه‌گذاری به صدور صندوق اشاره می‌کند و جدول عوارض به‌اشتباه افتتاح حساب را نوشته است. enum و نگاشت قطعی نوع خدمت در هیچ‌یک تأیید نشده؛ اعداد پروفایل آزمایشی، کد بانک نیستند. [جمع‌بندی دو سند؛ تعارض متن و enum نامشخص] | Investment-Service-Reference.pdf؛ صفحه 27؛ جدول 2 |
| `$.payId` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | شناسه وابسته به خدمت: در سند سرمایه‌گذاری شناسه درخواست صدور یا FundSeoRegisterNo آمده؛ در سند عوارض requestID یا InqueryFreeWayTollId ذکر شده است. ارتباط قطعی InqueryFreeWayTollId با InqueryId خروجی استعلام تعریف نشده است. [جمع‌بندی دو سند؛ نگاشت شناسه‌ها تأیید نشده] | Investment-Service-Reference.pdf؛ صفحه 27؛ جدول 2 |
| `$.amount` | اصلی | `integer` | بله | خیر | minimum=-9223372036854775808؛ maximum=9223372036854775807 | مبلغ عملیات؛ در شبیه‌ساز مبالغ پولی به ریال و در عمل به‌صورت عدد صحیح پردازش می‌شوند. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحه 27؛ جدول 2 |
| `$.extraData` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | اطلاعات تکمیلی درگاه در نوع string؛ نمونه ناسازگار سند نباید جایگزین نوع جدول شود. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحه 27؛ جدول 2 |

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | مدل نتیجه اختصاصی سرویس؛ در موارد فاقد schema، جزئیات قرارداد بانک نامشخص است. [شرح فنی افزوده‌شده؛ متن اصلی توضیح ندارد] | Investment-Service-Reference.pdf؛ صفحات 27, 28؛ سایر منابع در انتهای همین API |
| `$.data.url` | اصلی | `string \| null` | بله | بله | در schema قید بیشتری ثبت نشده | ادرس انتقال به درگاه | Investment-Service-Reference.pdf؛ صفحه 28؛ جدول 2 |

#### نکته قرارداد و حدود این شبیه‌سازی

- اسناد سرمایه‌گذاری و عوارض صریحاً ورود به خدمات بانکی را لازم می‌دانند؛ شبیه‌ساز برای این عملیات bank session می‌خواهد.
- جدول تولید لینک پرداخت paymentToken و extraData را string می‌داند ولی مثال paymentToken عددی با فاصله انتهای کلید و extraData شیء دارد. required بودن همه پنج فیلد در schema از ستون‌های خالی سند نتیجه قطعی نمی‌شود.
- enum serviceType، نحوه دریافت/اتصال paymentToken و نگاشت transactionToken مشخص نیست. تولید لینک پرداخت در حالت پیش‌فرض مسدود است؛ شناسه‌های آزمایشی سرویس، شناسه تأییدشده بانک نیستند.
- نام فیلد deep link، قرارداد callback و فهرست URLهای مجاز در سند مشخص نشده است؛ نباید returnUrl/deepLink اختراع شود.
- پروفایل پیش‌فرض unconfirmed؛ حالت مثبت فقط با BANK_SIM_PAYMENT_PROFILE=demo-explicit-service-map و grant مصنوعی. توکن‌های fixture هنگام ایجاد وضعیت تنها یک ساعت اعتبار دارند.

#### منابع اصلی و محل قرارداد

- [S13](#source-s13) `Investment-Service-Reference.pdf`، صفحات فیزیکی 27، 28
- [S21](#source-s21) `عوارض جاده ای.pdf`، صفحات فیزیکی 14، 15
- قرارداد اجرایی: `contracts/operations.json`، ردیف `generate_payment_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v22/payment.py`، تابع `dispatch`.

---

<a id="group-webviews"></a>

## ۱۲. نشانی وب‌ویوی خدمات

این ۲۳ عملیات فقط قرارداد دریافت URL را پوشش می‌دهند. خروجی شبیه‌ساز نشانی مصنوعی با دامنه `.invalid` است و برای آزمایش نمایش/مسیریابی خروجی کاربرد دارد. باز شدن واقعی، ورود، افتتاح حساب، رزرو، بیمه یا عملیات داخلی خدمات پشت این نشانی‌ها در این بسته اجرا نمی‌شود. تمام این APIها بدون بدنه و با X-Api-Key و Bearer فراخوانی می‌شوند؛ LoginUM برای این گروه در قرارداد محلی اجباری نیست.

<a id="op-get_webview_wallet_darik_url"></a>

### API 114 — دریافت آدرس وب‌ویو کیف پول داریک

شناسه قرارداد: `get_webview_wallet_darik_url`

دریافت آدرس وب‌ویو کیف پول داریک خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetWalletDarikUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو کیف پول داریک.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetWalletDarikUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 7؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 8؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetWalletDarikUrl`، جدول پاسخ 7
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_wallet_darik_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_omid_darik_url"></a>

### API 115 — دریافت آدرس وب‌ویو امید داریک

شناسه قرارداد: `get_webview_omid_darik_url`

دریافت آدرس وب‌ویو امید داریک خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetOmidDarikUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو امید داریک.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetOmidDarikUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 11؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 12؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetOmidDarikUrl`، جدول پاسخ 11
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_omid_darik_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_omid_health_url"></a>

### API 116 — دریافت آدرس وب‌ویو امید سلامت

شناسه قرارداد: `get_webview_omid_health_url`

دریافت آدرس وب‌ویو امید سلامت خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetOmidHealthUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو امید سلامت.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetOmidHealthUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 15؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 16؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetOmidHealthUrl`، جدول پاسخ 15
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_omid_health_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_samasoo_skill_advice_url"></a>

### API 117 — دریافت آدرس وب‌ویو مشاوره‌ی مهارت (سماسو)

شناسه قرارداد: `get_webview_samasoo_skill_advice_url`

دریافت آدرس وب‌ویو مشاوره‌ی مهارت (سماسو) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetSamasooSkillAdviceUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو مشاوره‌ی مهارت (سماسو).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetSamasooSkillAdviceUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 19؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 20؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetSamasooSkillAdviceUrl`، جدول پاسخ 19
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_samasoo_skill_advice_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_samasoo_job_advice_url"></a>

### API 118 — دریافت آدرس وب‌ویو مشاوره‌ی شغلی (سماسو)

شناسه قرارداد: `get_webview_samasoo_job_advice_url`

دریافت آدرس وب‌ویو مشاوره‌ی شغلی (سماسو) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetSamasooJobAdviceUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو مشاوره‌ی شغلی (سماسو).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetSamasooJobAdviceUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 23؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 24؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetSamasooJobAdviceUrl`، جدول پاسخ 23
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_samasoo_job_advice_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_samasoo_job_creation_facilities_url"></a>

### API 119 — دریافت آدرس وب‌ویو تسهیلات اشتغال‌زایی (سماسو)

شناسه قرارداد: `get_webview_samasoo_job_creation_facilities_url`

دریافت آدرس وب‌ویو تسهیلات اشتغال‌زایی (سماسو) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetSamasooJobCreationFacilitiesUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو تسهیلات اشتغال‌زایی (سماسو).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetSamasooJobCreationFacilitiesUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 27؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 28؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetSamasooJobCreationFacilitiesUrl`، جدول پاسخ 27
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_samasoo_job_creation_facilities_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_samasoo_recruitment_and_employment_url"></a>

### API 120 — دریافت آدرس وب‌ویو جذب و استخدام (سماسو)

شناسه قرارداد: `get_webview_samasoo_recruitment_and_employment_url`

دریافت آدرس وب‌ویو جذب و استخدام (سماسو) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetSamasooRecruitmentAndEmploymentUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو جذب و استخدام (سماسو).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetSamasooRecruitmentAndEmploymentUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 31؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 32؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetSamasooRecruitmentAndEmploymentUrl`، جدول پاسخ 31
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_samasoo_recruitment_and_employment_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_samasoo_resume_maker_url"></a>

### API 121 — دریافت آدرس وب‌ویو رزومه‌ساز (سماسو)

شناسه قرارداد: `get_webview_samasoo_resume_maker_url`

دریافت آدرس وب‌ویو رزومه‌ساز (سماسو) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetSamasooResumeMakerUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو رزومه‌ساز (سماسو).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetSamasooResumeMakerUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 35؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 36؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetSamasooResumeMakerUrl`، جدول پاسخ 35
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_samasoo_resume_maker_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_samasoo_education_url"></a>

### API 122 — دریافت آدرس وب‌ویو آموزش (سماسو)

شناسه قرارداد: `get_webview_samasoo_education_url`

دریافت آدرس وب‌ویو آموزش (سماسو) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetSamasooEducationUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو آموزش (سماسو).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetSamasooEducationUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 39؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 40؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetSamasooEducationUrl`، جدول پاسخ 39
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_samasoo_education_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_almas_url"></a>

### API 123 — دریافت آدرس وب‌ویو الماس

شناسه قرارداد: `get_webview_almas_url`

دریافت آدرس وب‌ویو الماس خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetAlmasUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو الماس.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetAlmasUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 43؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 44؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetAlmasUrl`، جدول پاسخ 43
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_almas_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_opening_account_url"></a>

### API 124 — دریافت آدرس وب‌ویو افتتاح حساب

شناسه قرارداد: `get_webview_opening_account_url`

دریافت آدرس وب‌ویو افتتاح حساب خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetOpeningAccountUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو افتتاح حساب.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetOpeningAccountUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 47؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 48؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetOpeningAccountUrl`، جدول پاسخ 47
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_opening_account_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_merchant_url"></a>

### API 125 — دریافت آدرس وب‌ویو پذیرندگان (مرچنت)

شناسه قرارداد: `get_webview_merchant_url`

دریافت آدرس وب‌ویو پذیرندگان (مرچنت) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetMerchantUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو پذیرندگان (مرچنت).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetMerchantUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 51؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 52؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetMerchantUrl`، جدول پاسخ 51
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_merchant_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_baker_nanino_url"></a>

### API 126 — دریافت آدرس وب‌ویو نانینو (نانوا)

شناسه قرارداد: `get_webview_baker_nanino_url`

دریافت آدرس وب‌ویو نانینو (نانوا) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetBakerNaninoUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو نانینو (نانوا).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetBakerNaninoUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 55؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 56؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetBakerNaninoUrl`، جدول پاسخ 55
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_baker_nanino_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_hotel_url"></a>

### API 127 — دریافت آدرس وب‌ویو هتل

شناسه قرارداد: `get_webview_hotel_url`

دریافت آدرس وب‌ویو هتل خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetHotelUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو هتل.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetHotelUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 59؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 60؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetHotelUrl`، جدول پاسخ 59
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_hotel_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_neo_tour_url"></a>

### API 128 — دریافت آدرس وب‌ویو نئوتور

شناسه قرارداد: `get_webview_neo_tour_url`

دریافت آدرس وب‌ویو نئوتور خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetNeoTourUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو نئوتور.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetNeoTourUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 63؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 64؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetNeoTourUrl`، جدول پاسخ 63
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_neo_tour_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_neo_parvaz_url"></a>

### API 129 — دریافت آدرس وب‌ویو نئوپرواز

شناسه قرارداد: `get_webview_neo_parvaz_url`

دریافت آدرس وب‌ویو نئوپرواز خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetNeoParvazUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو نئوپرواز.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetNeoParvazUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 67؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 68؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetNeoParvazUrl`، جدول پاسخ 67
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_neo_parvaz_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_bimeh_url"></a>

### API 130 — دریافت آدرس وب‌ویو بیمه

شناسه قرارداد: `get_webview_bimeh_url`

دریافت آدرس وب‌ویو بیمه خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetBimehUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو بیمه.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetBimehUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 71؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 72؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetBimehUrl`، جدول پاسخ 71
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_bimeh_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_arbain_bimeh_url"></a>

### API 131 — دریافت آدرس وب‌ویو بیمه‌ی اربعین

شناسه قرارداد: `get_webview_arbain_bimeh_url`

دریافت آدرس وب‌ویو بیمه‌ی اربعین خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetArbainBimehUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو بیمه‌ی اربعین.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetArbainBimehUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 75؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 76؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetArbainBimehUrl`، جدول پاسخ 75
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_arbain_bimeh_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_buyer_nanino_url"></a>

### API 132 — دریافت آدرس وب‌ویو نانینو (خریدار)

شناسه قرارداد: `get_webview_buyer_nanino_url`

دریافت آدرس وب‌ویو نانینو (خریدار) خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetBuyerNaninoUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو نانینو (خریدار).» یک شیء url با نشانی https://webview.example.invalid/simulator/GetBuyerNaninoUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 79؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 80؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetBuyerNaninoUrl`، جدول پاسخ 79
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_buyer_nanino_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_zar_investment_fund_url"></a>

### API 133 — دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری زر

شناسه قرارداد: `get_webview_zar_investment_fund_url`

دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری زر خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetZarInvestmentFundUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری زر.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetZarInvestmentFundUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 83؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 84؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetZarInvestmentFundUrl`، جدول پاسخ 83
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_zar_investment_fund_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_ganjineh_investment_fund_url"></a>

### API 134 — دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری گنجینه

شناسه قرارداد: `get_webview_ganjineh_investment_fund_url`

دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری گنجینه خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetGanjinehInvestmentFundUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری گنجینه.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetGanjinehInvestmentFundUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 87؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 88؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetGanjinehInvestmentFundUrl`، جدول پاسخ 87
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_ganjineh_investment_fund_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_bazr_investment_fund_url"></a>

### API 135 — دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری بازر

شناسه قرارداد: `get_webview_bazr_investment_fund_url`

دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری بازر خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetBazrInvestmentFundUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو صندوق سرمایه‌گذاری بازر.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetBazrInvestmentFundUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 91؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 92؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetBazrInvestmentFundUrl`، جدول پاسخ 91
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_bazr_investment_fund_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="op-get_webview_omid_krad_url"></a>

### API 136 — دریافت آدرس وب‌ویو امید کراد

شناسه قرارداد: `get_webview_omid_krad_url`

دریافت آدرس وب‌ویو امید کراد خروجی، URL ورود یا نمایش سرویس در WebView است؛ این API اجرای مستقیم عملیات داخلی آن خدمت یا اثبات نتیجه آن را تضمین نمی‌کند.

#### فراخوانی و دسترسی

| موضوع | مقدار |
| --- | --- |
| روش و URL | `GET http://192.168.250.199:7060/vas/v2/WebView/GetOmidKradUrl` |
| محل ورودی | بدون بدنه و بدون query. |
| رمزنگاری payload | خیر؛ JSON ساده |
| هدرها | `X-Api-Key` و `Authorization: Bearer <accessToken>` |
| نشست بانکی LoginUM | برای این عملیات در شبیه‌ساز لازم نیست؛ Bearer همچنان جز در GetToken لازم است |
| موفقیت HTTP | `200` |
| statusCode موفق در پوسته | `200`؛ همراه `isSuccess=true` |
| مدل پاسخ | `data` طبق جدول اختصاصی پایین، به‌علاوه statusCode/message/isSuccess طبق پوسته مشترک |

#### پیش‌شرط و رفتار واقعی شبیه‌ساز

**پیش‌شرط:** Bearer متعلق به مشتری فعال باشد؛ این خدمت ورودی کاربردی ندارد.

**رفتار و اثر بر وضعیت:** برای خدمت «دریافت آدرس وب‌ویو امید کراد.» یک شیء url با نشانی https://webview.example.invalid/simulator/GetOmidKradUrl برمی‌گرداند. قرارداد گرفتن URL شبیه‌سازی می‌شود؛ ورود یا اجرای سرویس ثالث انجام نمی‌شود.

**خطاهای محتمل محلی:** خطاهای مشترک API key، Bearer و GET دارای بدنه/query نامستند؛ خطای اجرای خدمت بیرونی در این endpoint مدل نمی‌شود. خطاهای مشترک حمل و احراز هویت نیز برقرارند.

#### ورودی: تمام فیلدها و شاخه‌ها

- ریشه: `{"type": "object", "required": [], "additionalProperties": false}`

فیلد کاربردی ورودی ندارد؛ قواعد ارسال بدنه در جدول فراخوانی مشخص شده است.

#### خروجی اختصاصی data: تمام فیلدها و مدل‌های تو در تو

| فیلد / مسیر JSON | شاخه مدل | نوع | الزام حضور در مدل محلی | null مجاز؟ | قیود ساختاری | معنی و کاربرد | مرجع فیلد |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `$.data` | اصلی | `object` | بله؛ کلید پوسته پاسخ | بله؛ طبق پوسته پاسخ | additionalProperties=false | خروجی سرویس (طبق جدول WebUrlResponse) | WebView-Services-Reference.docx؛ جدول 95؛ نام جدول: data |
| `$.data.url` | اصلی | `string` | بله | خیر | در schema قید بیشتری ثبت نشده | آدرس وب‌ویو | WebView-Services-Reference.docx؛ جدول 96؛ نام جدول: url |

#### نکته قرارداد و حدود این شبیه‌سازی

- این اسناد فقط X-Api-Key و توکن Bearer دریافتی GetToken را الزام می‌کنند و LoginUM را صریحاً پیش‌نیاز نمی‌دانند. سیاست bank_session در شبیه‌ساز را قرارداد مستقل بانک تلقی نکنید.
- نشانی غیرقابل استفاده واقعی برای شبیه‌سازی خروجی؛ این محدودیت متعارف شبیه‌ساز آفلاین است و به‌تنهایی حذف API محسوب نمی‌شود.

#### منابع اصلی و محل قرارداد

- [S17](#source-s17) `WebView-Services-Reference.docx`، بخش `API name: [GET] /vas/v2/WebView/GetOmidKradUrl`، جدول پاسخ 95
- قرارداد اجرایی: `contracts/operations.json`، ردیف `get_webview_omid_krad_url`؛ معادل OpenAPI در `contracts/openapi.json`.
- پیاده‌سازی محلی: `bank_api/sim_v21/__init__.py`، تابع `dispatch`.

---

<a id="source-register"></a>

## فهرست اسناد اصلی و مبنای ارجاع

مبنای این مرجع، ۲۱ فایل تحویلی شامل ۱۴ PDF با ۲۰۰ صفحه فیزیکی و ۷ DOCX است. برای PDF شماره صفحه فیزیکی فایل و برای DOCX نام بخش و شماره جدول آورده شده؛ شماره صفحه DOCX با نرم‌افزار و فونت تغییر می‌کند. نسخه سرمایه‌گذاری ۲۹ صفحه و عوارض ۱۶ صفحه فیزیکی دارند، حتی اگر اطلاعات جلد با آن متفاوت باشد. فایل‌های اصلی با manifest منبع مقایسه شده‌اند؛ SHA-256 هر ۲۱ فایل مطابق بوده است. این تطبیق منشأ فایل را اثبات می‌کند و رفع ابهام متن یا تأیید بانک نیست.

<a id="source-s01"></a>

**[S01] CardTransfer.pdf** — 15 صفحه PDF.

SHA-256: `b3a1e466189afa4b1e7f09f99882fc763467636150c217737682f3dd4c8d52e7`

<a id="source-s02"></a>

**[S02] ChangeCardStatus.docx** — 13 جدول DOCX.

SHA-256: `c1fc4b0da4b83d64b6548007b95932d225916ceb7dcde5c3517494f7375be5e6`

<a id="source-s03"></a>

**[S03] ChangePassword.pdf** — 10 صفحه PDF.

SHA-256: `5d2bd5ae54262ca7fd962f33d603a8538f3bf277eeb5cacddd52a416aa60f11d`

<a id="source-s04"></a>

**[S04] ChangeUserActiveState.pdf** — 9 صفحه PDF.

SHA-256: `9fa313120cd72fb54a2b710c9d6aa8ad86b879449bb49817729017cedc0181e6`

<a id="source-s05"></a>

**[S05] ChangeUserName.pdf** — 10 صفحه PDF.

SHA-256: `e153ed7f56f2ed474611513cd2c4dcb5aa28d3f6a2be73e275e19011e05328c5`

<a id="source-s06"></a>

**[S06] Cheque-Service-Reference.docx** — 140 جدول DOCX.

SHA-256: `661945f099889cd46c20ec6cde80b30240d61eb5e058f6135a2383cdc2aa1551`

<a id="source-s07"></a>

**[S07] CustomerInfo.pdf** — 8 صفحه PDF.

SHA-256: `9da3d347784a368bd04ae6bcb3ad1fa374a4cfda39fc3cb03bf6f6a28088d115`

<a id="source-s08"></a>

**[S08] Encryption-omidbank.pdf** — 5 صفحه PDF.

SHA-256: `5d59e69fa81a270a8d3920efc6d363fff3a5c9aa41cef2e2b6267a99bc3c120b`

<a id="source-s09"></a>

**[S09] FacilityScore.docx** — 19 جدول DOCX.

SHA-256: `9dae45878527ea621fe9aaf75965ff3cd72ce05546ba6b92d360728934bf8e98`

<a id="source-s10"></a>

**[S10] Get Deposit And Card List.pdf** — 9 صفحه PDF.

SHA-256: `1808a5a54206cbf730f255fc8f421a68016b3415f09ddd333220aec492336c19`

<a id="source-s11"></a>

**[S11] GiftCard.docx** — 91 جدول DOCX.

SHA-256: `2944218c687d7a4cc147d5fa283c815338be0bffefe18589a24282659b1e694e`

<a id="source-s12"></a>

**[S12] Installment.pdf** — 22 صفحه PDF.

SHA-256: `93251b468a3722985ebe629b6ef649ac972b2d9d1f6f0c9ece81d23902c1bd8f`

<a id="source-s13"></a>

**[S13] Investment-Service-Reference.pdf** — 29 صفحه PDF.

SHA-256: `94a8218df513e9af10cb9e2a54d28276c36b3c05bee0f750f6fbaa4a9e5e6121`

<a id="source-s14"></a>

**[S14] LoginUM.pdf** — 7 صفحه PDF.

SHA-256: `74b4eca963e52f9424aba78e5f1b5e273c310ac264641c067aef3b6df4f6ddaf`

<a id="source-s15"></a>

**[S15] MobileTransfer.docx** — 21 جدول DOCX.

SHA-256: `1f6137dcb9cbe6f314a7fd5d8fa23365a70b962f640428b0ac17eb84411c803b`

<a id="source-s16"></a>

**[S16] SmartTransfer.pdf** — 44 صفحه PDF.

SHA-256: `d7dcdb9799b281d3dab388edc847725e6bd21df7981e3b7d40533371c40c0eef`

<a id="source-s17"></a>

**[S17] WebView-Services-Reference.docx** — 97 جدول DOCX.

SHA-256: `8620d82e957c04aa2af4efdc2d5d594d31f70a5ac87e67fc21183020b56e3c86`

<a id="source-s18"></a>

**[S18] تبدیل شبا.pdf** — 6 صفحه PDF.

SHA-256: `4bbb11c639b9e5ceb90295b8e4880959729da4238c3f6fcd45e96f53d859b2af`

<a id="source-s19"></a>

**[S19] صورتحساب.docx** — 12 جدول DOCX.

SHA-256: `cc232619ac66ae65d956a190692a938090af810d9087aada71563b4738239bcd`

<a id="source-s20"></a>

**[S20] صورتحساب.pdf** — 10 صفحه PDF.

SHA-256: `428f7c21c3cfca6a46dad130083cf336d03279230183c04e400258df59b6ecdc`

<a id="source-s21"></a>

**[S21] عوارض جاده ای.pdf** — 16 صفحه PDF.

SHA-256: `720982c79f0fbc30756b6149268a496a1272d20a6dab86eaaec6f0eadcb47ca9`


<a id="local-extensions"></a>
## مرجع چهار API محلی شبیه‌ساز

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


<a id="contract-notes"></a>
## یادداشت قراردادها و حدود شبیه‌ساز مستقل بانک

تاریخ: ۲۰۲۶-۱۲-۰۶ — نشانی پایه: `http://192.168.250.199:7060`

این فایل ابهام‌های اسناد اصلی و تصمیم‌های محلی لازم برای مصرف درست شبیه‌ساز را ثبت می‌کند. شرح فیلدها و URL هر ۱۳۶ عملیات در [مرجع API همین راهنما](#group-auth) است. یک پاسخ موفق از شبیه‌ساز تنها اجرای مدل محلی را نشان می‌دهد؛ وقتی سند مدل یا جریان را مشخص نکرده، سازگاری دقیق با بانک تأیید نشده است.

## ۱. اندازه قرارداد و مسیرها

قرارداد اجرایی شامل ۱۳۶ عملیات، ۱۳۵ method/path اصلی و ۷ alias صریح است؛ در نتیجه ۱۴۲ method/path یکتا وجود دارد. یک دلیل اختلاف عدد عملیات و مسیر، دو مدل متفاوت `POST /Bank/v2/Transfer/TransferToOtherStep1` در صفحات ۵–۷ و ۱۱–۱۳ `SmartTransfer.pdf` است: مدل اول `pan/serviceType` برای فهرست سپرده و کارت، مدل دوم اطلاعات انتقال به دیگری است. تشخیص محلی با schema بدنه انجام می‌شود و بدنه ترکیبی رد می‌شود.

alias با `Password-change` و P بزرگ در این بسته اضافه شده و همان منطق `password-change` با p کوچک را اجرا می‌کند؛ اختلاف سرصفحه و مثال صفحه ۶ ChangePassword.pdf حفظ و پوشش داده شده است. سایر تفاوت‌های method/path تنها در aliasهای زیر پذیرفته می‌شوند؛ تبدیل عمومی حروف مسیر انجام نمی‌شود.


| عملیات | روش و URL جایگزین کامل | مرجع |
| --- | --- | --- |
| `get_token` | `POST http://192.168.250.199:7060/thirdpartybank/v2/Identity/GetToken` | LoginUM.pdf:3 |
| `verify_password_change_otp` | `POST http://192.168.250.199:7060/Identity/v2/Authentication/users/Password-change/otp/verify` | ChangePassword.pdf:6 (heading; the same page example uses lowercase password-change) |
| `get_customer_deposits` | `POST http://192.168.250.199:7060/Bank/v2/Bank/GetCustomerDeposits` | Get Deposit And Card List.pdf:4 |
| `get_my_cards` | `POST http://192.168.250.199:7060/bank/v2/UserData/GetMyCards` | Get Deposit And Card List.pdf:4 |
| `convert_card_number_to_iban` | `POST http://192.168.250.199:7060/v2/Bank/ConvertCardNumberToIban` | تبدیل شبا.pdf:5 |
| `inquiry_sayad_cheque_by_issuer` | `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByIssuer` | Cheque-Service-Reference.docx: endpoint summary table |
| `inquiry_sayad_cheque_by_giveback` | `POST http://192.168.250.199:7060/bank/v2/Cheque/InquirySayadChequeByGiveback` | Cheque-Service-Reference.docx: endpoint summary table |

<a id="unresolved-routes"></a>

## ۲. چهار ارجاع مستند بدون قرارداد تفصیلی

چهار مورد زیر در خلاصه یا توضیح جریان عوارض/خلافی نام برده شده‌اند، اما ورودی، خروجی و شرایط فراخوانی کامل ندارند. برای مورد چهارم حتی method مشخص نیست. در این بسته endpoint اجرایی برای آن‌ها تعریف نشده و نباید با قراردادی حدسی فراخوانی شوند. URLهای زیر صرفاً محل ارجاع متن هستند، نه وعده دسترس‌پذیری.


| عملکرد اشاره‌شده | method در سند | URL کامل ارجاع | منبع و نقص |
| --- | --- | --- | --- |
| دریافت آخرین نتیجه استعلام خلافی | GET | `http://192.168.250.199:7060/extradata/v2/CarPlateNumber/GetFinesInquiry` | عوارض جاده ای.pdf، صفحات 4؛ آخرین نتیجه ذخیره‌شده استعلام خلافی را دریافت می‌کند؛ ورودی و خروجی تفصیلی ارائه نشده است. |
| پرداخت هزینه استعلام خلافی از کیف پول | POST | `http://192.168.250.199:7060/payment/v2/WalletPayment/CarTrafficFinesInquiry` | عوارض جاده ای.pdf، صفحات 4, 5؛ هزینه استعلام خلافی ایجادشده برای پلاک را از کیف پول پرداخت می‌کند؛ قرارداد پرداخت و نحوه ارجاع به استعلام مشخص نشده است. |
| پرداخت جریمه با کیف پول | POST | `http://192.168.250.199:7060/payment/v2/WalletPayment/CarFinePayWithWallet` | عوارض جاده ای.pdf، صفحات 4, 5؛ جریمه‌های یک پلاک را یکجا یا جداگانه از کیف پول پرداخت می‌کند؛ مدل درخواست و نتیجه ارائه نشده است. |
| ایجاد استعلام پلیس برای خلافی خودرو | نامشخص | `http://192.168.250.199:7060/vas/v2/PoliceInquiry/CreateInquiry` | عوارض جاده ای.pdf، صفحات 5؛ طبق توضیح جریان سند، استعلام پلیس از نوع CarTrafficFines را آغاز می‌کند؛ روش HTTP و schema درخواست/پاسخ تعیین نشده‌اند. |

برای کامل‌شدن این جریان‌ها، قرارداد ایجاد استعلام، نوع استعلام، پرداخت هزینه استعلام، پرداخت جریمه، مدل نتیجه و رابطه شناسه‌ها باید از بانک دریافت شود. `get_car_plate_detail` فقط آخرین داده ذخیره‌شده پلاک را می‌خواند و جایگزین ایجاد استعلام پلیس نیست. در سند ChangeUserActiveState.pdf نیز با وجود عنوان فعال/غیرفعال، فقط عملیات غیرفعال‌سازی آمده و endpoint فعال‌سازی تعریف نشده است.

## ۳. خروجی‌هایی که مدل data ندارند

برای ۱۴ عملیات زیر مدل اختصاصی data از اسناد قابل استخراج کامل نیست. ممکن است جدول object بنویسد، مثال رشته یا null بدهد، یا صراحتاً مدل را نامشخص اعلام کند. schema آزاد محلی و خروجی نمونه هیچ‌کدام دلیل کامل‌بودن قرارداد بانک نیستند. nullپذیری پوسته پاسخ مستقل از این ابهام است.


| عملیات | کاربرد | رفتار نمونه محلی |
| --- | --- | --- |
| `add_installment_payment_other` | ثبت تسهیلات دیگران | تسهیلات موجود را با عنوان در فهرست تسهیلات ذخیره‌شده مشتری اضافه می‌کند و تکرار همان شماره را رد می‌کند. |
| `get_installments_others` | فهرست تسهیلات ذخیره‌شده دیگران | فهرست تسهیلات ذخیره‌شده متعلق به مشتری را برمی‌گرداند؛ شکل دقیق data قرارداد بانک در مستند تعریف نشده است. |
| `delete_installments_other` | حذف تسهیلات ذخیره‌شده دیگران | رکورد تسهیلات ذخیره‌شده متعلق به مشتری را حذف می‌کند. |
| `update_installments_other` | ویرایش تسهیلات ذخیره‌شده دیگران | عنوان رکورد تسهیلات ذخیره‌شده مشتری را تغییر می‌دهد. |
| `send_smart_harim_otp` | ارسال رمز پویای کارت در انتقال هوشمند | همان منطق رمز کارت‌به‌کارت را برای مسیر SmartTransfer اجرا می‌کند و مقدار 46 را لازم می‌داند. |
| `get_mobile_transfer_agreements` | قوانین و مقررات انتقال با موبایل | متن نمونه مقررات انتقال موبایلی را برمی‌گرداند. |
| `get_facility_score_summary` | دریافت امتیاز تسهیلات | جمع امتیاز مصنوعی سپرده‌های مشتری را برمی‌گرداند؛ شکل data و فرمول واقعی بانک معلوم نیست. |
| `get_facility_score` | دریافت جزئیات امتیاز تسهیلات | امتیاز و امتیاز قابل انتقال آزمایشی را برای هر سپرده برمی‌گرداند. |
| `get_facility_relation_types` | فهرست انواع نسبت (انتقال امتیاز) | یک کد نسبت DEMO برمی‌گرداند؛ این کد به‌عنوان کد بانک معرفی نشده است. |
| `inquiry_facility_score` | استعلام انتقال امتیاز تسهیلات | مالکیت مبدأ، هویت مقصد و مانده امتیاز را بررسی و مرجع درخواست انتقال امتیاز ایجاد می‌کند. |
| `send_facility_score_otp` | ارسال رمز یکبار مصرف انتقال امتیاز | برای مرجع معتبر انتقال امتیاز، رمز یکبارمصرف صادر می‌کند. |
| `verify_facility_score_otp` | تایید رمز یکبار مصرف انتقال امتیاز | رمز و تغییرنکردن مانده امتیاز را کنترل و امتیاز مصنوعی را بین دو سپرده منتقل می‌کند. |
| `get_gift_card_design_availability` | بررسی دسترس‌پذیری طرح کارت هدیه | پاسخ موفق با data=null می‌دهد؛ سند مدل داده دقیق ندارد و سناریوی ناموجود بودن همه طرح‌ها در fixture پیش‌فرض پیاده نشده است. |
| `get_selected_cheque_recipients` | دریافت گیرنده منتخب | گیرندگان ذخیره‌شده مختص مشتری را با شکل محلی data برمی‌گرداند. |

مدل داخلی برخی objectها، از جمله بخش‌های `orderPreview.card/receiver` در ویرایش پیش‌فاکتور هدیه و برخی objectهای سرمایه‌گذاری/bankAccounts نیز تعیین نشده است. `object` بدون properties را نباید خودسرانه به یک مجموعه فیلد ثابت تبدیل کرد. مدل ورودی پیش‌فاکتور هدیه الزاماً همان مدل خروجی آن نیست؛ شبیه‌ساز زیرمجموعه صریحی را قبول می‌کند و اشیای پشتیبانی‌نشده ممکن است 409 بدهند.

## ۴. دو عملیات با پیش‌فرض unconfirmed

| عملیات | علت | رفتار پیش‌فرض | پروفایل آزمایشی اختیاری |
| --- | --- | --- | --- |
| `change_password` | ChangePassword.pdf صفحه ۸ فیلدهای تغییر نام کاربری currentUsername/newUsername/token را تکرار کرده و نام واقعی فیلد رمز مشخص نیست | HTTP409؛ تغییر رمز اعمال نمی‌شود | `BANK_PASSWORD_CHANGE_PROFILE=demo-documented-fields-as-passwords`؛ currentUsername رمز قدیم و newUsername رمز جدید تفسیر می‌شود |
| `generate_payment_url` | enum serviceType، دریافت و اتصال paymentToken، رابطه transactionToken/payId و callback نامشخص‌اند | HTTP409؛ لینک تولید نمی‌شود | `BANK_SIM_PAYMENT_PROFILE=demo-explicit-service-map`؛ فقط grant آزمایشی و URL مصنوعی |

فعال‌کردن این پروفایل‌ها انتخاب صریح برای سناریوی آزمایشی است؛ تعبیر آن‌ها تأییدشده بانک نیست. درگاه آزمایشی وجه برداشت یا تسویه نمی‌کند و وضعیت نتیجه آن `URL_ONLY_NOT_PAID` است. tokenهای fixture هنگام ساخت وضعیت اعتبار محدود دارند؛ پس از انقضا، وجود رشته در fixture به معنی معتبر بودن آن نیست.

در صفحه ۲۷ سند سرمایه‌گذاری، payId به requestID یا FundSeoRegisterNo ارجاع می‌دهد؛ صفحه ۱۴ عوارض requestID یا InqueryFreeWayTollId را آورده است. رابطه این نام‌ها با InqueryId خروجی عوارض روشن نیست. جدول paymentToken و extraData را string می‌داند، در حالی که مثال با جدول ناسازگار است. schema محلی جدول را مبنا قرار داده؛ کلید تازه مانند returnUrl/deepLink برای پرکردن خلأ سند افزوده نشده است.

## ۵. رمزنگاری و نشست

AES با کلید ۳۲ بایت، GCM با nonce دوازده بایت و tag شانزده بایت، و RSA PKCS#1 v1.5 روی متن UTF-8ِ Base64 کلید AES در Encryption-omidbank.pdf صفحات ۳–۵ مشخص‌اند. ترتیب سریال‌سازی AesGcmCiphertext و پوسته پاسخ در آن سند موجود نیستند. این بسته صریحاً `nonce-tag-ciphertext` و پاسخ `encryptedData` را انتخاب می‌کند. تغییر این دو بدون هماهنگ‌کردن کلاینت موجب شکست رمزگشایی می‌شود؛ ادعای تطبیق بیت‌به‌بیت با بانک واقعی بر این اساس ممکن نیست.

جدول LoginUM شماره موبایل و مثال آن userName/password دارد. هر دو شاخه در schema نگه داشته شده‌اند، اما حالت فقط موبایل پیش‌فرض خاموش است. hasTwoFactorAuthentication در جدول عدد nullable و در نمونه boolean است؛ schema محلی هر دو را در شاخه‌های مربوط حفظ می‌کند. مقادیر نشست، مهلت OTP، مرجع‌ها و تمدید مجوز بانکی، رفتار اجرایی شبیه‌سازند و باید با بانک جداگانه تأیید شوند. refreshToken مصنوعی به معنی وجود API مستند refresh نیست.

## ۶. زمان، مبلغ، صفحه‌بندی و سررسید

مبالغ مالی این شبیه‌ساز در سناریوهای پرداخت به ریال صحیح بررسی می‌شوند. در چک، سند ویرایش مبلغ را double و دریافت پیش‌نویس را long nullable نوشته است؛ محدودکردن پرداخت به ریال صحیح تفسیر محلی است. بسیاری از فیلدهای long تاریخی فقط Timestamp نامیده شده‌اند؛ استفاده از ثانیه Unix در شبیه‌ساز، پاسخ به خلأ واحد زمان در سند است.

صفحه‌بندی عمومی و صورتحساب صفرمبناست و pageSize=0 به اندازه پیش‌فرض ۲۰ تعبیر می‌شود. سرمایه‌گذاری یک‌مبناست، pageSize در آن ۱ تا ۱۰۰ و تاریخ فیلترها ISO میلادی است. enumها و sortFields سرمایه‌گذاری تنها در دامنه محلی اجرا می‌شوند. در تنظیمات صندوق، روزهای هفته طبق متن سند `0=Sunday` تا `6=Saturday` و ساعت به شکل HH:mm:ss است؛ نباید آن را خودکار شنبه‌مبنا کرد.

تعداد و مبلغ سررسیدشده در GetInstallments از ردیف دارای مانده مثبت و برنامه معتبر با `due_date <= today(Asia/Tehran)` محاسبه می‌شود. قسط سررسید امروز داخل جمع و قسط آینده خارج از جمع است. تاریخ سررسید و زمان قطع روز بانکی در اسناد برای این محاسبه کامل تعیین نشده‌اند، بنابراین این مرز روز، قرارداد شبیه‌ساز است. با مانده مثبت و نبود برنامه قابل اعتماد، دو جمع nullable مقدار null می‌گیرند؛ اگر کل تسهیلات تسویه باشد، هر دو صفرند حتی بدون برنامه تاریخ. delayDay مقدار ذخیره‌شده fixture است و از اختلاف تاریخ سررسید و امروز به‌صورت پویا محاسبه نمی‌شود؛ نمونه‌های فعلی صفر دارند. جریمه و تخفیف بانکی نیز با فرمول واقعی محاسبه نمی‌شوند. [Installment.pdf صفحه فیزیکی ۱۰: delayDay از نوع int nullable، بدون فرمول دیرکرد؛ اجرای محلی: bank_api/installment_schedule.py، maturity_totals.]

در داده تازه بسته، اولین تسهیلات هر مشتری برنامه تاریخ معتبر ندارد؛ از null خروجی آن نباید نبود بدهی معوق استنتاج شود. نمونه‌های ۲۴ماهه دیگر سناریوهای پرداخت‌نشده، پرداخت جزئی و پرداخت کامل بعضی ردیف‌ها را پوشش می‌دهند. جدول داده واقعی بسته در README آمده است.

## ۷. انتقال، دفتر مالی و تکرار درخواست

سقف، کارمزد، نوع مقصد و محدودیت شمار ورودی پل از پروفایل آزمایشی انتخاب‌شده می‌آیند. این اعداد نرخ یا قاعده روز بانک واقعی معرفی نشده‌اند. برای اصل مبلغ A و کارمزد F، مانده مبدأ A+F کم می‌شود و مقصد A دریافت می‌کند. مبلغ ردیف برداشت صورتحساب A+F و ردیف واریز مقصد A است. دفتر و مانده در تراکنش محلی با هم تغییر می‌کنند؛ تسویه بیرونی ساتنا/پایا/پل اجرا نمی‌شود.

تأییدهای دارای tracker و توکن پرداخت کارت، تکرار با ورودی یکسان را با رسید قبلی پاسخ می‌دهند؛ مصرف همان مرجع با داده متفاوت رد می‌شود. TransferToOwn در بدنه کلید idempotency مستند ندارد. تکرار ساده آن بدون سازوکار پیگیری محلی می‌تواند دو انتقال مستقل ایجاد کند. اختیارات پیگیری و محافظ قسط در namespace محلی شبیه‌ساز، قرارداد بانک نیستند؛ جزئیات آن‌ها باید از راهنمای بسته/کد محلی خوانده شود.

مدل `get_transfer_deposit_and_card_list` مقدار serviceType را طبق enum سند می‌پذیرد ولی فهرست را براساس آن محدود نمی‌کند؛ همه سپرده‌های مشتری با کارت مرتبط بازمی‌گردند. فهرست انواع serviceType در SmartTransfer.pdf صفحه ۵ آمده، اما الگوریتم دقیق شرایط انتخاب سپرده برای هر خدمت شرح داده نشده است. در OTP کارت هوشمند، مثال مقدار 0 دارد ولی سند کارت‌به‌کارت مقدار 46 را برای این کار ذکر می‌کند؛ اجرای محلی هر دو مسیر OTP را با 46 انجام می‌دهد.

## ۸. وضعیت‌هایی که در این بسته فقط بخشی از جریان را مدل می‌کنند

| حوزه | رفتار اجراشده | حد باقی‌مانده |
| --- | --- | --- |
| پرداخت خودکار اقساط | مالکیت بررسی و تنظیم auto و سپرده ذخیره می‌شود | موتور زمان‌بندی پرداخت و مسیر مستند خاموش‌کردن وجود ندارد |
| یادآور چک | تنظیم یادآور پایدار می‌شود | اعلان زمان‌بندی‌شده واقعی ارسال نمی‌شود |
| انتقال چک | زمینه‌های آماده انتقال fixture و کنترل نقش/استعلام | API ایجاد requestId انتقال و تعیین گیرنده در سند غایب است |
| کارت هدیه | فهرست‌ها، پیش‌فاکتور، صدور اولیه، OTP و برداشت محلی | چاپ/تحویل بیرونی، سناریوی رد اعتبار و عدم دسترس‌پذیری طرح کامل نیست |
| پیش‌فاکتور هدیه | requestId=0 پیش‌نویس جاری؛ ادغام بخش‌های پشتیبانی‌شده | جریان شناسه و مدل داخلی ورودی در سند مشخص نیست |
| ابطال سرمایه‌گذاری | اعتبارسنجی، رزرو واحد، درخواست Pending | تسویه وجه و نهایی‌سازی با NAV انجام نمی‌شود |
| خودرو | ذخیره پلاک و خواندن جزئیات موجود؛ عوارض fixture | استعلام تازه پلیس و جریان‌های چهارگانه ناقص اجرا نمی‌شوند |
| اطلاعات فرعی مشتری/تسهیلات | شکل خروجی طبق schema با داده مصنوعی | برخی فیلدها مقدار قالب یا ثابت دارند؛ صحت شکل، محاسبه کامل معنای بانکی نیست |
| WebView | ۲۳ endpoint دریافت URL | نشانی‌ها .invalid هستند؛ خدمات پشت URL اجرا نمی‌شوند |

## ۹. دقت نوشتار، required و شرح فیلدها

ستون Nullable=Yes در سند، به‌تنهایی به معنی مجاز بودن حذف فیلد نیست. «-» یا خالی نیز حکم قطعی درباره null/required نمی‌دهد. مرجع API الزام حضور و nullپذیری را جدا و به‌عنوان قرارداد محلی آورده و موارد نامشخص را علامت زده است. همه شاخه‌های oneOf/anyOf و مدل جایگزین PlateNumber در جدول‌ها حضور دارند.

بزرگی حروف برخی کلیدها در جدول و مثال متفاوت است. دو LoanTypeTitle و LoanStateTitle با همان حرف بزرگ حفظ شده‌اند. درخواست عوارض در نمونه plateNumber و در جدول PlateNumber است؛ هر دو شاخه صریح پذیرفته می‌شوند. کلیدهای پاسخ عوارض TotalBill/LockedByPolice/Date/InqueryId همان نوشتار سند را دارند. تطبیق منبع با نام مشابه به معنی مجاز بودن هر نوع تغییر case در کلاینت نیست.

شرح‌های کپی‌شده سند به‌عنوان تعریف قطعی تکرار نشده‌اند. به‌ویژه در LoginUM صفحه ۶، توضیح accessToken/isBankCustomer/bankCustomerNumber و بعضی فیلدهای وضعیت با محتوای پاسخ همخوان نیست؛ در عوارض صفحه ۱۳ نیز توضیح چهار فیلد پاسخ از پوسته API دیگری کپی شده است. مرجع API توضیح کاربردی و منشأ تفسیر را جدا نشان می‌دهد. برای investment appeal، شناسه خود درخواست عدد و شناسه صندوق رشته است؛ در nested fund.id نباید نوع appeal.id به اشتباه اعمال شود. فیلدهای جریمه هر آیتم نیز مربوط به همان جریمه‌اند، نه جمع کل پلاک.

## ۱۰. منبع قابل بازبینی

مرجع اصلی بانک همان ۲۱ سند تحویلی است. در انتهای api_reference.md فهرست فایل‌ها، تعداد صفحه/جدول و SHA-256 آمده و برای هر API صفحه یا بخش/جدول اصلی مشخص است. شمار فیلدهای مرجع با قرارداد جاری برابر است: ۳۰۴ ورودی و ۱۲۰۳ خروجی اختصاصی؛ پوسته مشترک جدا مستند شده است. schema کامل اجرایی در contracts/operations.json و OpenAPI در contracts/openapi.json قرار دارد.

این یادداشت ابهام را حل‌شده اعلام نمی‌کند. برای تأیید نهایی سازگاری با بانک، باید قرارداد چهار ارجاع غایب، مدل‌های data نامشخص، مدل صحیح تغییر رمز، پروفایل رمزنگاری روی شبکه، روابط شناسه پرداخت/چک/هدیه و قواعد مالی/سررسید از بانک تکمیل شوند.


## نگهداری، آزمون و ماندگاری دادهٔ شبیه‌ساز

### وضعیت و اجرای مجدد

```bash
docker compose ps
docker compose logs --tail 100 bank-simulator
docker compose restart bank-simulator
```

SQLite در `/state/bank.sqlite3` داخل volume اختصاصی ذخیره می‌شود. حساب‌ها، پرداخت‌ها، تغییرات نام کاربری/رمز، تنظیمات و سابقه با restart یا rebuild باقی می‌مانند. یک سرور مشترک یعنی پرداختی که شما انجام می‌دهید در مشاهدهٔ بعدی همان مشتری توسط هم‌تیمی دیده می‌شود. برای تست‌های مستقل معمولاً شما از demo1 و هم‌تیمی از demo2 استفاده کنید؛ انتقال بین این دو به‌طور طبیعی هر دو مانده را تغییر می‌دهد.

توقف بدون حذف داده:

```bash
docker compose down
```

**بازنشانی کامل فقط در صورت نیاز به پاک‌کردن تمام داده‌های آزمایشی:** دستور زیر volume این پروژه را حذف می‌کند؛ موجودی‌ها، اقساط پرداخت‌شده، نشست‌ها و تغییرات کاربری از بین می‌روند. پس از اجرای مجدد، fixture اولیه و رمزهای جدول کاربران برمی‌گردند.

```bash
docker compose down --volumes
docker compose up -d --build
```

فایل fixture به معنی وضعیت لحظه‌ای بانک نیست؛ ویرایش آن جایگزین دادهٔ پایدار موجود نمی‌شود. سرویس با یک worker اجرا می‌شود و تغییرات مالی در تراکنش SQLite ثبت می‌شوند. دادهٔ دو کلاینت با فرآیند جداگانه یا فایل کپی‌شدهٔ مستقل ذخیره نمی‌شود.

### اجرای آزمون‌های بسته

```bash
docker compose exec bank-simulator python scripts/run_tests.py
```

آزمون‌ها پایگاه داده و کلید موقت خودشان را می‌سازند و وضعیت `/state` سرویس جاری را تغییر نمی‌دهند. بخشی از آزمون‌ها جریان تمام136 عملیات را با fixtureهای تاریخیِ همراه تست و پروفایل صریح آزمایشی برای دو قرارداد مبهم اجرا می‌کند. آزمون‌های مالی و TCP جداگانه روی fixture فعلی دوکاربره و `sepah-demo-v2` اجرا می‌شوند. شمار عملیات موفق، اثبات صحت تمام سناریوهای هر عملیات یا قراردادهای نامشخص بانک نیست.

گزارش نسخهٔ تحویلی در `reports/verification.json` و خروجی آزمون‌ها در `reports/tests.log` قرار دارد. محدودیت محیط اعتبارسنجی نیز در همان گزارش آمده است. در زمان تهیهٔ بسته، Docker/Podman در محیط بررسی موجود نبود؛ **image کانتینر و دسترسی به IP واقعی میزبان شما اینجا اجرا و تأیید نشده است**. entrypoint خود برنامه روی TCP، رمزنگاری، هر دو کاربر، انتقال و پرداخت، و حفظ داده پس از restart اجرا شده‌اند. Compose، Dockerfile، مسیرهای COPY، مالکیت volume و closure فایل قفل وابستگی‌ها جدا بررسی شده‌اند. نسخه‌های نصب‌شدهٔ محیط آزمون در گزارش ثبت شده و الزاماً با تمام pinهای image یکی نیستند.

### رفع خطاهای رایج

| علامت | بررسی مربوط به همین شبیه‌ساز |
|---|---|
| خطای bind یا `cannot assign requested address` | وجود IP `192.168.250.199` روی میزبان؛ سپس `BANK_BIND_IP` و پورت منتشرشده |
| هم‌تیمی وصل نمی‌شود، health داخل کانتینر آماده است | آدرس مشترک، اتصال شبکه و ورودی TCP7060 در فایروال میزبان |
| `Invalid host header` | host مقصد باید در `BANK_ALLOWED_HOSTS` باشد؛ تغییر IP بدون اصلاح این مقدار کافی نیست |
| مرورگر خطای CORS دارد | origin دقیق صفحه در `BANK_ALLOWED_ORIGINS`؛ مقدار بدون slash انتهایی و بدون path؛ سپس `docker compose up -d` |
| HTTP401 قبل از ورود | API key، دریافت GetToken برای همان ملی/موبایل، سپس LoginUM و ارسال Bearer جدید |
| HTTP401 بعد از چند دقیقه | تفکیک انقضای access token و مجوز یک‌ساعته (پیش‌فرض قابل تنظیم) بانک؛ جریان ورود را تازه کنید |
| HTTP400 برای login یا POST بانکی | بدنهٔ plaintext را مستقیماً به مسیر رمز‌شده نفرستید؛ کلید عمومی، GCM layout، field casing و schema را بررسی کنید |
| OTP درست است ولی رد می‌شود | ارسال OTP مربوط، ترتیب مراحل، همان نشست، عدم انقضا/مصرف و محدودیت تلاش؛ ثابت بودن123456 کافی نیست |
| HTTP409 برای تغییر رمز یا لینک پرداخت | در تنظیم پیش‌فرض ناشی از قرارداد ناقص مستند است؛ بخش ابهام‌ها را ببینید |
| موجودی با restart مقدار اولیه نمی‌شود | رفتار درست volume پایدار است؛ reset کامل تنها با دستور صریح حذف volume انجام می‌شود |
| نتیجهٔ درخواست مالی پس از timeout معلوم نیست | درخواست مستقل جدید نسازید؛ اگر پیگیری محلی فعال کرده‌اید از status استفاده کنید و شاهد نتیجه را بررسی کنید |
| Swagger باز نمی‌شود ولی API کار می‌کند | صفحهٔ Swagger به assetهای CDN نیاز دارد؛ راهنمای Markdown، OpenAPI JSON یا کلاینت نمونه قابل استفاده‌اند |

### تغییرات محدود و علت آن‌ها

| تغییر | علت |
|---|---|
| صورتحساب بدهکار شامل `amount + fee` | رفع اختلاف بازتولیدشدهٔ کاهش مانده با گردش؛ schema بانک تغییر نکرد |
| جمع اقساط سررسیدشده از برنامهٔ معتبر و تاریخ تهران | رفع صفر نادرست؛ مدل نامشخص به‌صورت null و تسویه کامل صفر گزارش می‌شود |
| alias مستند `Password-change/otp/verify` | پوشش spelling عنوان مستند، با حفظ مسیر lowercase |
| CORS با allowlist صریح | امکان درخواست مستقیم دو کلاینت مرورگری با همان قرارداد احراز هویت |
| entrypoint، Compose، fixture و کلید محلی، کلاینت و آزمون | اجرای مستقل همین سرویس و یکسان‌بودن تنظیم اتصال تیم |

نام، نوع، required/nullable و ساختار request/response تمام136 عملیات نسبت به رجیستری مبنا حفظ شده است. تغییرات جاری بانک شامل schema تازه، تغییر نام فیلد یا endpoint حدسی برای چهار ارجاع ناقص نیست. مقایسهٔ قرارداد و فهرست فایل‌های تغییرکرده داخل گزارش بسته آمده است.
