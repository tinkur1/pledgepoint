import os

from django import forms
from django.conf import settings
from django.core.validators import MaxValueValidator

from .models import Homework, LibraryItem

ALLOWED = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".txt", ".jpg", ".jpeg", ".png",
           ".webp", ".heic", ".gif", ".mp3", ".m4a", ".ogg", ".wav", ".mp4", ".webm", ".mov"}


def check_file(f):
    ext = os.path.splitext(f.name)[1].lower()
    if ext not in ALLOWED:
        raise forms.ValidationError(f"{f.name}: this type of file can't be uploaded. Use PDF, Word, PowerPoint, "
                                    "Excel, photos, audio or video.")
    if f.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise forms.ValidationError(f"{f.name} is larger than {settings.MAX_UPLOAD_MB} MB.")
    return f


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [check_file(super(MultipleFileField, self).clean(f, initial)) for f in files]


class HomeworkForm(forms.ModelForm):
    attachments = MultipleFileField(label="Attach files", help_text="Worksheets, photos of the board, etc.")

    class Meta:
        model = Homework
        fields = ["title", "instructions", "due_at", "max_mark", "topics"]
        widgets = {"due_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                   "topics": forms.CheckboxSelectMultiple}
        labels = {"due_at": "Due", "max_mark": "Out of"}

    def __init__(self, *args, school_class=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["topics"].queryset = school_class.topics.all()
        self.fields["topics"].required = False
        if not school_class.topics.exists():
            del self.fields["topics"]


class SubmissionForm(forms.Form):
    text = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}), required=False, label="Your answer",
                           help_text="Type here, add photos of your exercise book, or both.")
    files = MultipleFileField(label="Photos or files")

    def clean(self):
        data = super().clean()
        if not data.get("text", "").strip() and not data.get("files"):
            raise forms.ValidationError("Add an answer or at least one photo or file before handing in.")
        return data


class MarkForm(forms.Form):
    mark = forms.DecimalField(required=False, min_value=0, decimal_places=1, max_digits=6)
    teacher_comment = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), required=False, label="Comment")

    def __init__(self, *args, max_mark=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_mark = max_mark
        if max_mark:
            self.fields["mark"].label = f"Mark (out of {max_mark})"
            self.fields["mark"].validators.append(MaxValueValidator(max_mark, f"The mark can't be more than {max_mark}."))
            self.fields["mark"].widget.attrs["max"] = max_mark
        else:
            del self.fields["mark"]

    def clean(self):
        data = super().clean()
        if self.max_mark and data.get("mark") is None and not data.get("teacher_comment", "").strip():
            raise forms.ValidationError("Give a mark, a comment, or both.")
        return data


class LibraryItemForm(forms.ModelForm):
    class Meta:
        model = LibraryItem
        fields = ["title", "description", "file", "link", "topics"]
        widgets = {"topics": forms.CheckboxSelectMultiple}

    def __init__(self, *args, school_class=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["topics"].queryset = school_class.topics.all()
        self.fields["topics"].required = False
        if not school_class.topics.exists():
            del self.fields["topics"]

    def clean_file(self):
        f = self.cleaned_data.get("file")
        return check_file(f) if f and hasattr(f, "size") and not getattr(f, "_committed", False) else f

    def clean(self):
        data = super().clean()
        if not data.get("file") and not data.get("link"):
            raise forms.ValidationError("Upload a file or add a link.")
        return data
