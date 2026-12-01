from django import forms

from .models import GradeBand, Role, School, SchoolClass, Term, Topic


class SchoolClassForm(forms.ModelForm):
    class Meta:
        model = SchoolClass
        fields = ["name", "level", "subject", "board", "teachers"]
        widgets = {"teachers": forms.CheckboxSelectMultiple}

    def __init__(self, *args, school=None, can_pick_teachers=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["board"].choices = school.boards() or [("ZIMSEC", "ZIMSEC")]
        self.fields["board"].label = "Exam board"
        if can_pick_teachers:
            from accounts.models import User
            self.fields["teachers"].queryset = User.objects.filter(
                memberships__school=school, memberships__role=Role.TEACHER, memberships__status="active").distinct()
            self.fields["teachers"].required = False
        else:
            del self.fields["teachers"]


class TopicForm(forms.ModelForm):
    class Meta:
        model = Topic
        fields = ["name"]
        labels = {"name": "Add a topic"}
        help_texts = {"name": "As it appears in your syllabus or scheme of work, e.g. Quadratic equations."}


class InviteStudentsForm(forms.Form):
    emails = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}),
                             help_text="One email address per line. Each student gets their own link.")

    def clean_emails(self):
        raw = [e.strip().lower() for e in self.cleaned_data["emails"].replace(",", "\n").splitlines() if e.strip()]
        bad, valid = [], []
        for e in raw:
            try:
                valid.append(forms.EmailField().clean(e))
            except forms.ValidationError:
                bad.append(e)
        if bad:
            raise forms.ValidationError(f"These don't look like email addresses: {', '.join(bad)}")
        if len(valid) > 100:
            raise forms.ValidationError("Up to 100 at a time, please.")
        return list(dict.fromkeys(valid))


class InviteGuardianForm(forms.Form):
    email = forms.EmailField()
    relationship = forms.CharField(max_length=40, help_text="e.g. Mother, Uncle, Grandmother")


class StudentLoginInviteForm(forms.Form):
    email = forms.EmailField(help_text="The student's own email. They'll get a link to set a password.")


class InviteStaffForm(forms.Form):
    email = forms.EmailField()
    role = forms.ChoiceField(choices=[(Role.TEACHER, "Teacher"), (Role.ADMIN, "School admin"),
                                      (Role.BURSAR, "Bursar / accounts (fees only)")])


class SchoolSettingsForm(forms.ModelForm):
    class Meta:
        model = School
        fields = ["name", "town", "contact_email", "contact_phone", "offers_zimsec", "offers_cambridge",
                  "show_class_average", "show_class_position"]
        labels = {"show_class_average": "Show the class average next to results",
                  "show_class_position": "Show position in class (e.g. 5th of 40)"}


class GradeBandForm(forms.ModelForm):
    class Meta:
        model = GradeBand
        fields = ["label", "min_percent"]
        labels = {"label": "Grade", "min_percent": "From (%)"}


class TermForm(forms.ModelForm):
    class Meta:
        model = Term
        fields = ["name", "starts_on", "ends_on"]
        widgets = {"starts_on": forms.DateInput(attrs={"type": "date"}),
                   "ends_on": forms.DateInput(attrs={"type": "date"})}
