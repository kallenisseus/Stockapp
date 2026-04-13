from django import forms
from django.utils.translation import gettext_lazy as _

from search.models import Company

from .models import UserPreference


class UserPreferenceForm(forms.ModelForm):
    class Meta:
        model = UserPreference
        fields = ["language", "currency"]
        labels = {
            "language": _("Language"),
            "currency": _("Currency"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ("language", "currency"):
            self.fields[field_name].widget.attrs["class"] = "form-select"


class WatchlistAddForm(forms.Form):
    ticker = forms.CharField(
        max_length=20,
        label=_("Add stock by ticker"),
        widget=forms.TextInput(
            attrs={
                "placeholder": "AAPL",
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )

    def clean_ticker(self):
        ticker = self.cleaned_data["ticker"].strip()
        company = Company.objects.filter(ticker__iexact=ticker).first()
        if not company:
            raise forms.ValidationError(_("Ticker not found."))
        self.cleaned_data["company"] = company
        return ticker
