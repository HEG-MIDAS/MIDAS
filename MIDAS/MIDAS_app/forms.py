from django import forms
import django.forms.widgets
from .models import Token, User
import datetime
import hashlib
import secrets
from dateutil.relativedelta import relativedelta


def get_token() -> str:
    """Jeton aléatoire (générateur cryptographique), 32 caractères sûrs dans une URL ou un en-tête."""
    return secrets.token_urlsafe(24)


class DateInput(forms.DateInput):
    input_type = 'date'


class DateSelection(forms.Form):
    starting_date = forms.DateTimeField(widget=DateInput(attrs={'class':'input'}), label='Date de début ', required=True)
    ending_date = forms.DateTimeField(widget=DateInput(attrs={'class':'input'}), label='Date de fin ', required=True)

    def __init__(self, *args, **kwargs):
        super(DateSelection, self).__init__(*args, **kwargs)
        for visible in self.visible_fields():
            visible.field.widget.attrs['class'] = 'input w-full'

class TokenForm(forms.ModelForm):
    EXPIRATION = [
        ('M1', '1 mois'),
        ('M3', '3 mois'),
        ('M6', '6 mois'),
        ('A1', '12 mois'),
        ('N0', 'N\'expire pas'),
    ]

    name = forms.CharField(max_length=255,label='Nom du jeton')
    expire = forms.CharField(label='Date d\'expiration',max_length=2,widget=forms.Select(choices=EXPIRATION))

    def __init__(self, *args, **kwargs):
        super(TokenForm, self).__init__(*args, **kwargs)
        for visible in self.visible_fields():
            if(isinstance(visible.field.widget,django.forms.widgets.Select)):
                visible.field.widget.attrs['class'] = 'select w-full'
            elif(isinstance(visible.field.widget,django.forms.widgets.TextInput)):
                visible.field.widget.attrs['class'] = 'input w-full'

    class Meta:
        model = Token
        fields = ('name','expire')
    def save(self,user):
        token = super(TokenForm, self).save(commit=False)
        current_date = datetime.datetime.now()
        expire_date = None
        if self.cleaned_data['expire'] == 'M1':
            expire_date = current_date + relativedelta(months=1)
        elif self.cleaned_data['expire'] == 'M3':
            expire_date = current_date + relativedelta(months=3)
        elif self.cleaned_data['expire'] == 'M6':
            expire_date = current_date + relativedelta(months=6)
        elif self.cleaned_data['expire'] == 'A1':
            expire_date = current_date + relativedelta(years=1)
        elif self.cleaned_data['expire'] == 'N0':
            expire_date = None
        else:
            return None

        token.expire_at = expire_date
        tk = get_token()
        # seule l'empreinte est conservée : le jeton n'est montré qu'une fois, à sa création
        token.hash = hashlib.sha256(tk.encode()).hexdigest()
        token.user = user

        token.save()
        return tk

