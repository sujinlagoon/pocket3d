from django.conf import settings
from decouple import config

def credentials_ready(code, mode):
    if code == 'cod':
        return True
    if code not in ('cashfree','razorpay') or mode not in ('test','live'):
        return False
    if mode == 'live' and not config('PAYMENTS_ALLOW_LIVE',default=False,cast=bool):
        return False
    prefix = code.upper() + '_' + mode.upper() + '_'
    names = ('APP_ID','SECRET_KEY') if code == 'cashfree' else ('KEY_ID','KEY_SECRET','WEBHOOK_SECRET')
    return all(bool(config(prefix+n,default='').strip()) for n in names)