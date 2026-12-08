from decimal import Decimal

from django import forms

from .models import CapitalCall, Commitment, Deposit


class DepositForm(forms.ModelForm):
    class Meta:
        model = Deposit
        fields = ["commitment", "call", "amount", "bank_reference", "proof"]
        widgets = {"proof": forms.FileInput(attrs={"accept": "application/pdf,.pdf"})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["commitment"].queryset = Commitment.objects.filter(investor=user)
        self.fields["call"].queryset = CapitalCall.objects.filter(commitment__investor=user)
        self.fields["call"].required = False
        self.fields["call"].label = "Capital call (optional)"
        self.fields["call"].help_text = "Pick the call this payment is for, if any."

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= Decimal("0"):
            raise forms.ValidationError("Enter an amount greater than zero.")
        return amount

    def clean(self):
        cleaned = super().clean()
        commitment, call = cleaned.get("commitment"), cleaned.get("call")
        if commitment and call and call.commitment_id != commitment.pk:
            self.add_error("call", "This call belongs to a different commitment.")
        return cleaned
