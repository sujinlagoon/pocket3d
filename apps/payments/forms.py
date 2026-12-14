import re
from django import forms
from .models import PaymentMethod
from .gateways.config import credentials_ready

class PaymentMethodForm(forms.ModelForm):
    class Meta:
        model = PaymentMethod
        fields = ['enabled','mode','sort_order','is_default','cod_fee','cod_min','cod_max','cod_pincodes','cod_made_to_order','maintenance_message']
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.instance.code != 'cod':
            for name in list(self.fields):
                if name.startswith('cod_'): self.fields.pop(name)
        else:
            self.fields.pop('mode')
    def clean(self):
        data = super().clean()
        if data.get('enabled') and not credentials_ready(self.instance.code,data.get('mode','test')):
            self.add_error('enabled','Configure credentials and live safety lock first.')
        if data.get('is_default') and not data.get('enabled'):
            self.add_error('is_default','Default method must be enabled.')
        if self.instance.code == 'cod':
            for name in ('cod_fee','cod_min','cod_max'):
                if data.get(name) is not None and data[name] < 0: self.add_error(name,'Must be nonnegative.')
            if data.get('cod_min') is not None and data.get('cod_max') is not None and data['cod_min'] > data['cod_max']:
                self.add_error('cod_max','Maximum must be at least minimum.')
            pins = [x.strip() for x in data.get('cod_pincodes','').split(',') if x.strip()]
            if any(not re.fullmatch(r'[1-9][0-9]{5}',x) for x in pins): self.add_error('cod_pincodes','Enter valid six-digit PIN codes.')
            else: data['cod_pincodes'] = ','.join(dict.fromkeys(pins))
        return data