from datetime import date
from decimal import Decimal

from django import forms
from django.conf import settings

from .models import ShareApplication

COMMON = ["phone", "postal_address", "email", "number_of_shares", "total_value", "payment_date"]
PERSONAL = ["full_name", "gender", "occupation", "residential_address", "father_village", "mother_village"]
GROUP = ["business_name", "nature_of_business", "ipa_number", "street_address", "contact_person"]


class ShareForm(forms.ModelForm):
    REQUIRED = ()

    class Meta:
        model = ShareApplication
        fields = COMMON
        widgets = {
            "payment_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "number_of_shares": forms.NumberInput(attrs={"min": 1, "step": 1}),
            "postal_address": forms.Textarea(attrs={"rows": 2}),
        }

    total_value = forms.DecimalField(
        label="Total share purchase value (K)", max_digits=14, decimal_places=2, min_value=Decimal("0.01"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.REQUIRED:
            self.fields[name].required = True
        for field in self.fields.values():
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs.setdefault("rows", 2)
        price = settings.MIHL_SHARE_PRICE
        if price:
            self.fields["total_value"].help_text = f"The price is K{Decimal(price):,.2f} per share."

    def clean_number_of_shares(self):
        shares = self.cleaned_data["number_of_shares"]
        if shares < 1:
            raise forms.ValidationError("Enter at least one share.")
        return shares

    def clean_payment_date(self):
        when = self.cleaned_data["payment_date"]
        if self.instance.pk is None and when < date.today():
            raise forms.ValidationError("Choose today or a later date. You pay after the Board approves.")
        return when

    def clean(self):
        cleaned = super().clean()
        price, shares, value = settings.MIHL_SHARE_PRICE, cleaned.get("number_of_shares"), cleaned.get("total_value")
        if price and shares and value is not None and value != Decimal(price) * shares:
            self.add_error("total_value", f"{shares:,} shares at K{Decimal(price):,.2f} come to K{Decimal(price) * shares:,.2f}.")
        return cleaned

    def top_fields(self):
        return [self[n] for n in self.TOP]

    def identity_fields(self):
        return [self[n] for n in self.IDENTITY]

    def contact_fields(self):
        return [self[n] for n in ("phone", "postal_address", "email")]

    def share_fields(self):
        return [self[n] for n in ("number_of_shares", "total_value", "payment_date")]


class PersonalShareForm(ShareForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gender"].widget = forms.RadioSelect(choices=self.fields["gender"].choices)

    TOP = PERSONAL + ["phone", "postal_address", "email"]
    IDENTITY = PERSONAL
    REQUIRED = ("full_name", "gender", "occupation", "residential_address", "father_village", "mother_village")

    class Meta(ShareForm.Meta):
        fields = PERSONAL + COMMON
        widgets = {**ShareForm.Meta.widgets}


class GroupShareForm(ShareForm):
    TOP = GROUP + ["phone", "postal_address", "email"]
    IDENTITY = GROUP
    REQUIRED = ("business_name", "nature_of_business", "ipa_number", "street_address", "contact_person")

    class Meta(ShareForm.Meta):
        fields = GROUP + COMMON
        labels = {"phone": "Contact person’s phone numbers"}


FORM_FOR_KIND = {"personal": PersonalShareForm, "group": GroupShareForm}


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(
        choices=[("approve", "Approve"), ("disapprove", "Do not approve")], widget=forms.RadioSelect,
    )
    note = forms.CharField(
        required=False, label="Note to the applicant", widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Required when not approving. If approving, you may add where to collect the bank details.",
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == "disapprove" and not (cleaned.get("note") or "").strip():
            self.add_error("note", "Tell the applicant why.")
        return cleaned
