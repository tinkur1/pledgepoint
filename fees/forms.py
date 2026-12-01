import os
from decimal import Decimal

from django import forms
from django.utils import timezone

from schools.models import School, SchoolClass

from .models import Charge, Payment

PROOF_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf"}


def _money(field):
    field.widget.attrs.update({"inputmode": "decimal", "step": "0.01", "min": "0.01"})
    return field


class PaymentForm(forms.ModelForm):
    """Used by families ('I've paid') and by the bursar ('Record a payment')."""

    class Meta:
        model = Payment
        fields = ["amount", "currency", "method", "paid_on", "reference", "for_charge", "proof", "note"]
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"}), "method": forms.RadioSelect}
        labels = {"paid_on": "Date paid", "for_charge": "What it's for",
                  "proof": "Proof of payment", "note": "Note"}
        help_texts = {"proof": "A photo of the bank slip or a screenshot of the EcoCash message. JPG, PNG or PDF, up to 10 MB."}

    def __init__(self, *args, school=None, student=None, open_charges=None, finance=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["currency"] = forms.ChoiceField(choices=[(c, c) for c in school.currency_list()])
        self.fields["method"].choices = Payment.Method.choices
        _money(self.fields["amount"])
        self.fields["for_charge"].queryset = Charge.objects.filter(school=school, student=student, is_cancelled=False)
        self.fields["for_charge"].required = False
        self.fields["for_charge"].empty_label = "General payment towards the balance"
        self.fields["for_charge"].help_text = ""
        self.fields["paid_on"].initial = timezone.localdate()
        if finance:
            self.fields["proof"].help_text = "Optional, e.g. a scan of the bank deposit slip."

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a is None or not a.is_finite() or a <= 0:
            raise forms.ValidationError("Enter the amount paid, more than 0.")
        if a > Decimal("10000000"):
            raise forms.ValidationError("That amount looks too large. Check it.")
        return a

    def clean_paid_on(self):
        d = self.cleaned_data["paid_on"]
        if d > timezone.localdate():
            raise forms.ValidationError("The payment date can't be in the future.")
        return d

    def clean_proof(self):
        f = self.cleaned_data.get("proof")
        if f and hasattr(f, "size") and not getattr(f, "_committed", False):
            if os.path.splitext(f.name)[1].lower() not in PROOF_TYPES:
                raise forms.ValidationError("Upload a photo (JPG or PNG) or a PDF.")
            if f.size > 10 * 1024 * 1024:
                raise forms.ValidationError("The file is larger than 10 MB.")
        return f

    def clean(self):
        data = super().clean()
        if data.get("method") in (Payment.Method.ECOCASH, Payment.Method.BANK, Payment.Method.ONLINE) and \
                not data.get("reference", "").strip():
            self.add_error("reference", "Enter the transaction or bank reference so the school can find the payment.")
        return data


class ChargeForm(forms.Form):
    WHO = [("student", "One student"), ("class", "A class"), ("level", "A whole level (e.g. all Form 3)"),
           ("school", "Every student in the school")]
    title = forms.CharField(max_length=160, help_text="e.g. Term 1 2027 school fees, Trip to Victoria Falls")
    category = forms.ChoiceField(choices=Charge.Category.choices)
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    currency = forms.ChoiceField()
    due_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    term = forms.ModelChoiceField(queryset=None, required=False)
    notes = forms.CharField(max_length=300, required=False, label="Note for families")
    who = forms.ChoiceField(choices=WHO, widget=forms.RadioSelect, label="Who pays it", initial="class")
    student = forms.IntegerField(required=False, widget=forms.HiddenInput)
    school_class = forms.ModelChoiceField(queryset=None, required=False, label="Class")
    level = forms.ChoiceField(required=False, label="Level")

    def __init__(self, *args, school=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["currency"].choices = [(c, c) for c in school.currency_list()]
        self.fields["term"].queryset = school.terms.all()
        self.fields["school_class"].queryset = SchoolClass.objects.filter(school=school, is_archived=False)
        levels = sorted(set(SchoolClass.objects.filter(school=school, is_archived=False).values_list("level", flat=True)))
        self.fields["level"].choices = [("", "Choose a level")] + [(lv, lv) for lv in levels]
        _money(self.fields["amount"])

    def clean(self):
        data = super().clean()
        who = data.get("who")
        if who == "student" and not data.get("student"):
            self.add_error("who", "Search for and choose the student first.")
        if who == "class" and not data.get("school_class"):
            self.add_error("school_class", "Choose the class.")
        if who == "level" and not data.get("level"):
            self.add_error("level", "Choose the level.")
        return data


class PaymentSettingsForm(forms.ModelForm):
    class Meta:
        model = School
        fields = ["currencies", "students_see_fees", "ecocash_details", "bank_details", "cash_details",
                  "online_payment_link"]
        widgets = {"bank_details": forms.Textarea(attrs={"rows": 4})}

    def clean_currencies(self):
        cur = [c.strip() for c in self.cleaned_data["currencies"].split(",") if c.strip()]
        if not cur:
            raise forms.ValidationError("Enter at least one currency, e.g. USD.")
        for c in cur:
            if not c.isalpha() or len(c) > 5:
                raise forms.ValidationError(f"'{c}' isn't a currency code. Use codes like USD, ZiG or ZAR.")
        return ",".join(cur)
