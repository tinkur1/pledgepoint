from django import forms

from .models import Exam, Question

DT = {"type": "datetime-local"}


class ExamForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = ["kind", "title", "instructions", "term", "time_limit_minutes", "opens_at", "closes_at", "out_of"]
        widgets = {"opens_at": forms.DateTimeInput(attrs=DT, format="%Y-%m-%dT%H:%M"),
                   "closes_at": forms.DateTimeInput(attrs=DT, format="%Y-%m-%dT%H:%M"),
                   "kind": forms.RadioSelect}
        labels = {"kind": "Type of paper", "time_limit_minutes": "Time limit (minutes)",
                  "opens_at": "Opens", "closes_at": "Closes", "out_of": "Total marks (paper exams only)"}
        help_texts = {
            "opens_at": "Class mocks: when students can start. Leave blank to open when you publish.",
            "out_of": "For an end-of-term exam written on paper. Online papers add up their questions.",
        }

    def __init__(self, *args, school=None, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ("opens_at", "closes_at"):
            self.fields[f].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["term"].queryset = school.terms.all()
        self.fields["term"].required = False
        self.fields["kind"].choices = [
            (Exam.Kind.PRACTICE, "Practice paper: students take it any time, as often as they like, and see answers straight away"),
            (Exam.Kind.CLASS_MOCK, "Class mock exam: one attempt, optional time limit; results shown when you release them"),
            (Exam.Kind.TERM, "End-of-term exam: written on paper; you enter marks and comments"),
        ]

    def clean(self):
        data = super().clean()
        if data.get("kind") == Exam.Kind.TERM and not data.get("out_of"):
            self.add_error("out_of", "Enter the total marks for the paper.")
        o, c = data.get("opens_at"), data.get("closes_at")
        if o and c and c <= o:
            self.add_error("closes_at", "Closing time must be after the opening time.")
        return data


class QuestionForm(forms.ModelForm):
    choice_1 = forms.CharField(max_length=300, required=False, label="Option A")
    choice_2 = forms.CharField(max_length=300, required=False, label="Option B")
    choice_3 = forms.CharField(max_length=300, required=False, label="Option C")
    choice_4 = forms.CharField(max_length=300, required=False, label="Option D")
    choice_5 = forms.CharField(max_length=300, required=False, label="Option E")
    correct = forms.ChoiceField(choices=[("", "—")] + [(str(i), "ABCDE"[i - 1]) for i in range(1, 6)],
                                required=False, label="Correct option")

    class Meta:
        model = Question
        fields = ["type", "prompt", "marks", "topic", "accepted_answers", "explanation"]
        widgets = {"prompt": forms.Textarea(attrs={"rows": 3}), "accepted_answers": forms.Textarea(attrs={"rows": 2}),
                   "explanation": forms.Textarea(attrs={"rows": 2}), "type": forms.RadioSelect}
        labels = {"type": "Question type", "prompt": "Question"}

    def __init__(self, *args, school_class=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["topic"].queryset = school_class.topics.all()
        self.fields["topic"].required = False
        if self.instance.pk and self.instance.type == Question.Type.MCQ:
            for i, ch in enumerate(self.instance.choices.all()[:5], start=1):
                self.fields[f"choice_{i}"].initial = ch.text
                if ch.is_correct:
                    self.fields["correct"].initial = str(i)

    def clean(self):
        data = super().clean()
        t = data.get("type")
        if t == Question.Type.MCQ:
            opts = [data.get(f"choice_{i}", "").strip() for i in range(1, 6)]
            if sum(1 for o in opts if o) < 2:
                raise forms.ValidationError("Give at least two options.")
            c = data.get("correct")
            if not c or not opts[int(c) - 1]:
                self.add_error("correct", "Choose which option is correct.")
        if t == Question.Type.SHORT and not data.get("accepted_answers", "").strip():
            self.add_error("accepted_answers", "List at least one accepted answer, or make it a written answer.")
        return data

    def options(self):
        d = self.cleaned_data
        return [(d.get(f"choice_{i}", "").strip(), str(i) == d.get("correct")) for i in range(1, 6)
                if d.get(f"choice_{i}", "").strip()]
