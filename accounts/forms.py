from django import forms
from django.contrib.auth import password_validation

from schools.models import School, SchoolClass

from .models import User


class LoginForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class AccountFields(forms.Form):
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "given-name"}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "family-name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                               help_text="At least 8 characters. Avoid common passwords.")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("There's already an account with this email. Sign in first, then join.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("password"):
            probe = User(first_name=data.get("first_name", ""), last_name=data.get("last_name", ""),
                         email=data.get("email"))
            try:
                password_validation.validate_password(data["password"], probe)
            except forms.ValidationError as e:
                self.add_error("password", e)
        return data

    def create_user(self):
        d = self.cleaned_data
        return User.objects.create_user(email=d["email"], password=d["password"], first_name=d["first_name"].strip(),
                                        last_name=d["last_name"].strip())


class InviteAccountForm(AccountFields):
    """Email comes from the invitation, so it isn't asked again."""

    def __init__(self, *args, invite_email=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.invite_email = invite_email
        del self.fields["email"]

    def clean(self):
        self.cleaned_data["email"] = self.invite_email
        return super().clean()


def _school_by_code(code):
    return School.objects.filter(code=code.strip().upper(), is_active=True).first()


class CodesMixin(forms.Form):
    school_code = forms.CharField(max_length=6, help_text="6 characters, from the school.")
    class_code = forms.CharField(max_length=6, help_text="6 characters, from the teacher.")

    def clean(self):
        data = super().clean()
        sc, cc = data.get("school_code"), data.get("class_code")
        if sc and cc:
            school = _school_by_code(sc)
            klass = SchoolClass.objects.filter(code=cc.strip().upper(), school=school, is_archived=False).first() \
                if school else None
            if not school:
                self.add_error("school_code", "We couldn't find a school with this code. Check it with the school.")
            elif not klass:
                self.add_error("class_code", "This class code doesn't match a class at that school.")
            else:
                data["school"], data["school_class"] = school, klass
        return data


class StudentJoinForm(CodesMixin, AccountFields):
    field_order = ["first_name", "last_name", "email", "password", "school_code", "class_code"]


class StudentJoinExistingForm(CodesMixin):
    pass


class GuardianWithCodeForm(forms.Form):
    """The child already uses PledgePoint: their Family code is on their Me page."""
    family_code = forms.CharField(max_length=8, help_text="8 characters, on your child's Me page in the app.")
    school_code = forms.CharField(max_length=6)
    relationship = forms.CharField(max_length=40, help_text="e.g. Mother, Father, Aunt, Grandfather")

    def clean(self):
        data = super().clean()
        if data.get("family_code") and data.get("school_code"):
            school = _school_by_code(data["school_code"])
            child = User.objects.filter(family_code=data["family_code"].strip().upper()).first()
            if not school:
                self.add_error("school_code", "We couldn't find a school with this code.")
            elif not child or not child.memberships.filter(school=school, role="student").exists():
                self.add_error("family_code", "This Family code doesn't match a student at that school.")
            else:
                data["school"], data["child"] = school, child
        return data


class GuardianNewChildForm(CodesMixin):
    """The child has no account yet: the guardian adds them and the teacher approves."""
    child_first_name = forms.CharField(max_length=150, label="Child's first name")
    child_last_name = forms.CharField(max_length=150, label="Child's last name")
    relationship = forms.CharField(max_length=40, help_text="e.g. Mother, Father, Aunt, Grandfather")
    field_order = ["child_first_name", "child_last_name", "relationship", "school_code", "class_code"]


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone", "email_notifications"]
        labels = {"email_notifications": "Email me when something needs my attention"}
