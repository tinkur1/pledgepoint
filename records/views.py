from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from core.access import is_staff_of_student, require
from core.decorators import staff_required

from .models import StudentActivity


class ActivityForm(forms.ModelForm):
    class Meta:
        model = StudentActivity
        fields = ["kind", "title", "detail", "term", "year"]
        labels = {"kind": "Type", "title": "Name", "term": "Term"}

    def __init__(self, *args, school=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["term"].queryset = school.terms.all()
        self.fields["term"].required = False
        self.fields["year"].initial = timezone.localdate().year

    def clean_year(self):
        y = self.cleaned_data["year"]
        if not 2000 <= y <= timezone.localdate().year + 1:
            raise forms.ValidationError("Enter a year such as 2026.")
        return y


@staff_required
def activity_add(request, pk):
    student = get_object_or_404(User, pk=pk)
    require(is_staff_of_student(request.user, student, request.school))
    form = ActivityForm(request.POST or None, school=request.school,
                        initial={"kind": request.GET.get("kind", StudentActivity.Kind.SPORT)})
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        a.school, a.student, a.added_by = request.school, student, request.user
        if a.term and a.term.school_id != request.school.pk:
            a.term = None
        a.save()
        messages.success(request, f"Added to {student.first_name}'s profile.")
        return redirect("schools:student_detail", pk=student.pk)
    return render(request, "records/activity_form.html", {"form": form, "student": student})


@require_POST
@staff_required
def activity_delete(request, pk):
    a = get_object_or_404(StudentActivity, pk=pk, school=request.school)
    require(is_staff_of_student(request.user, a.student, request.school))
    sid = a.student_id
    a.delete()
    messages.success(request, "Removed.")
    return redirect("schools:student_detail", pk=sid)
