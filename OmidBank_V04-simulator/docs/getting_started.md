# راهنمای کامل Bank Simulator مستقل امیدبانک

**نسخهٔ تحویل:** `2.2.1-standalone.20261215`

> راهنمای تغییرات و داده غنی: [RICH_DEMO_FA.md](RICH_DEMO_FA.md). قراردادهای بانکی بدون تغییر؛ در دیتابیس تازه حالت rich-v1 فعال است. جدول‌های مانده اولیه در راهنمای زیر مربوط به مبالغ پایه قبل از ثبت گردش غنی هستند.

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

مرجع ماشین‌خوان مشترک داخل بسته در `contracts/operations.json` و `contracts/openapi.json` است. نسخهٔ OpenAPI سرور نیز از `http://192.168.250.199:7060/openapi.json` قابل دریافت است. در OpenAPI، `x-plaintext-request-schema` مدل پیش از رمزنگاری و `x-decrypted-response-schema` مدل پس از رمزگشایی است. مسیر مشترک دو عملیات انتقال با `x-operation-ids` مشخص می‌شود.

صفحهٔ اختیاری `http://192.168.250.199:7060/docs` از همین OpenAPI استفاده می‌کند؛ فایل‌های نمایشی Swagger را از CDN می‌گیرد و برای بارگذاری آن‌ها ممکن است اینترنت لازم باشد. خود API، فایل Markdown، JSON قرارداد و کلاینت نمونه پس از build به آن CDN وابسته نیستند. Swagger رمزنگاری plaintext را خودکار انجام نمی‌دهد؛ برای APIهای رمز‌شده از کلاینت نمونه یا پوستهٔ رمز‌شدهٔ درست استفاده کنید.

برای کنترل یکسان‌بودن نسخهٔ قرارداد، مقدار `x-contract-sha256` در OpenAPI سرور باید با SHA256 فایل `contracts/operations.json` همین بسته برابر باشد. مقدار این نسخه:

```text
7e28158b99a8da03da18a29c7dc96f2cab3e65b276dac5b53f3e8a014bdf6a7d
```
