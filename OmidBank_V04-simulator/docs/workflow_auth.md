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


### تنظیم اعتبار نشست
`BANK_SESSION_TTL_SECONDS` در Compose به‌صورت پیش‌فرض ۳۶۰۰ ثانیه است. بازه مجاز ۳۶۰۰ تا ۸۶۴۰۰ ثانیه است. اعتبار توکن اولیه GetToken مستقل و یک ساعت است؛ توکن LoginUM و مجوز بانکی جدید از همین تنظیم پیروی می‌کنند. نشست‌های قدیمی با راه‌اندازی مجدد تمدید نمی‌شوند.
