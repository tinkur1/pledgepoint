"""PledgePoint's own back office: schools and hosting usage. Platform staff see counts and storage, never
pupils' work, marks or messages."""
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from learning.models import HomeworkAttachment, LibraryItem, SubmissionFile
from schools.curricula import country_choices
from schools.models import Invite, Membership, Role, School, SchoolClass, Status
from schools.services import send_invite
from core import csvsafe


def platform_staff(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def usage_for(school):
    storage = 0
    for model, path in ((SubmissionFile, "submission__homework__school_class__school"),
                        (HomeworkAttachment, "homework__school_class__school"),
                        (LibraryItem, "school_class__school")):
        storage += model.objects.filter(**{path: school}).aggregate(s=Sum("size_bytes"))["s"] or 0
    count = lambda role: Membership.objects.filter(school=school, role=role, status=Status.ACTIVE).count()  # noqa: E731
    return {"students": count(Role.STUDENT), "guardians": count(Role.GUARDIAN), "teachers": count(Role.TEACHER),
            "admins": count(Role.ADMIN), "classes": SchoolClass.objects.filter(school=school, is_archived=False).count(),
            "storage_bytes": storage, "storage_gb": round(storage / 1024 ** 3, 3)}


class NewSchoolForm(forms.ModelForm):
    admin_email = forms.EmailField(label="School administrator's email",
                                   help_text="They get an invitation to set up classes and invite teachers.")

    class Meta:
        model = School
        fields = ["name", "town", "country", "offers_zimsec", "offers_cambridge", "hosting", "contact_email",
                  "contact_phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = country_choices(enabled_only=True)


class SchoolAdminForm(forms.ModelForm):
    class Meta:
        model = School
        fields = ["hosting", "is_active"]


@platform_staff
def dashboard(request):
    schools = School.objects.all()
    rows = [{"school": s, "usage": usage_for(s)} for s in schools]
    totals = {k: sum(r["usage"][k] for r in rows) for k in ("students", "guardians", "teachers", "storage_bytes")}
    return render(request, "platformadmin/dashboard.html", {"rows": rows, "totals": totals})


@platform_staff
def school_create(request):
    form = NewSchoolForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        school = form.save()
        inv = Invite.objects.create(school=school, email=form.cleaned_data["admin_email"], role=Role.ADMIN,
                                    invited_by=request.user)
        send_invite(inv)
        messages.success(request, f"{school.name} created. Invitation sent to {inv.email}.")
        return redirect("platformadmin:dashboard")
    return render(request, "platformadmin/school_form.html", {"form": form})


@platform_staff
def school_detail(request, pk):
    school = get_object_or_404(School, pk=pk)
    form = SchoolAdminForm(request.POST or None, instance=school)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Saved.")
        return redirect("platformadmin:school_detail", pk=school.pk)
    return render(request, "platformadmin/school_detail.html", {"school": school, "form": form,
                                                                 "usage": usage_for(school)})


@platform_staff
def usage_csv(request):
    """For the separate hosting line on each school's invoice: one row per school, taken at download time."""
    resp = HttpResponse(content_type="text/csv")
    stamp = timezone.localtime().strftime("%Y-%m-%d")
    resp["Content-Disposition"] = f'attachment; filename="pledgepoint-hosting-usage-{stamp}.csv"'
    w = csvsafe.writer(resp)
    w.writerow(["Snapshot date", "School", "School code", "Hosting", "Active", "Students", "Parents/guardians",
                "Teachers", "Admins", "Classes", "Storage (GB)"])
    for s in School.objects.all():
        u = usage_for(s)
        w.writerow([stamp, s.name, s.code, s.get_hosting_display(), "yes" if s.is_active else "no", u["students"],
                    u["guardians"], u["teachers"], u["admins"], u["classes"], u["storage_gb"]])
    return resp
