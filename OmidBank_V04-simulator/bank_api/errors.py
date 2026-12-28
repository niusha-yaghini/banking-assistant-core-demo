class BankError(Exception):
    def __init__(self,message='ورودی نامعتبر یا عدم امکان انجام عملیات',http_status=400,status_code=400):
        super().__init__(message)
        self.message=message
        self.http_status=http_status
        self.status_code=status_code
    def payload(self):
        return {'data':None,'statusCode':self.status_code,'message':self.message,'isSuccess':False}

def denied(): return BankError('عدم دسترسی',401,220)
def expired(): return BankError('زمان استفاده از خدمات بانکی به اتمام رسیده، مجدداً وارد شوید.',401,403)
