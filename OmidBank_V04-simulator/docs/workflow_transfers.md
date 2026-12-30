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
