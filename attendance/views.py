from datetime import date, datetime, timedelta

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from comms.services import notify_student_and_family
from core import csvsafe
from core.access import (can_manage_class, can_view_student, children_of, is_school_admin, require,
                         student_classes)
from core.decorators import admin_required, school_required, staff_required
from schools.models import SchoolClass

from .models import Mark, Register, TimetableSlot


def _parse_day(raw):
    try:
        d = datetime.strptime(raw, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return timezone.localdate()
    return min(d, timezone.localdate())


@staff_required
def take_register(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    day = _parse_day(request.POST.get("date") or request.GET.get("date"))
    students = list(klass.active_students().order_by("first_name", "last_name"))
    register = Register.objects.filter(school_class=klass, date=day).first()
    marks = {m.student_id: m for m in register.marks.all()} if register else {}
    if request.method == "POST":
        with transaction.atomic():
            register, _ = Register.objects.get_or_create(school_class=klass, date=day,
                                                         defaults={"taken_by": request.user})
            register.taken_by = request.user
            register.save()
            to_notify = []
            for st in students:
                status = request.POST.get(f"s{st.pk}", Mark.Status.PRESENT)
                if status not in Mark.Status.values:
                    status = Mark.Status.PRESENT
                m, _ = Mark.objects.get_or_create(register=register, student=st)
                m.status, m.note = status, request.POST.get(f"n{st.pk}", "")[:200]
                if status in (Mark.Status.ABSENT, Mark.Status.LATE) and not m.family_notified:
                    m.family_notified = True
                    to_notify.append((st, m.get_status_display()))
                m.save()
        for st, label in to_notify:
            notify_student_and_family(st, request.school, "attendance",
                                      f"{st.first_name} was marked {label.lower()} in {klass.name} on {day:%a %d %b}",
                                      f"/students/{st.pk}/")
        messages.success(request, f"Register saved for {day:%A %d %B}." +
                         (f" {len(to_notify)} family(ies) told about an absence or late arrival." if to_notify else ""))
        return redirect(f"{request.path}?date={day:%Y-%m-%d}")
    rows = [{"student": st, "mark": marks.get(st.pk)} for st in students]
    return render(request, "attendance/register.html", {
        "klass": klass, "day": day, "rows": rows, "register": register, "statuses": Mark.Status.choices,
        "prev": day - timedelta(days=1), "next": day + timedelta(days=1) if day < timezone.localdate() else None})


@admin_required
def overview(request):
    """Today across the school: which registers are in, and who is away."""
    school = request.school
    day = _parse_day(request.GET.get("date"))
    classes = list(SchoolClass.objects.filter(school=school, is_archived=False).prefetch_related("teachers"))
    taken = {r.school_class_id: r for r in Register.objects.filter(school_class__in=classes, date=day)}
    away = Mark.objects.filter(register__date=day, register__school_class__school=school,
                               status__in=[Mark.Status.ABSENT, Mark.Status.LATE, Mark.Status.EXCUSED]) \
        .select_related("student", "register__school_class").order_by("student__first_name")
    return render(request, "attendance/overview.html", {
        "day": day, "rows": [{"klass": c, "register": taken.get(c.pk)} for c in classes],
        "n_taken": len(taken), "away": away, "prev": day - timedelta(days=1),
        "next": day + timedelta(days=1) if day < timezone.localdate() else None})


@admin_required
def export_csv(request):
    school = request.school
    end = _parse_day(request.GET.get("to"))
    start = _parse_day(request.GET.get("from")) if request.GET.get("from") else end - timedelta(days=30)
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="attendance-{start:%Y-%m-%d}-to-{end:%Y-%m-%d}.csv"'
    w = csvsafe.writer(resp)
    w.writerow(["Date", "Class", "Student", "Status", "Note"])
    for m in Mark.objects.filter(register__school_class__school=school, register__date__gte=start,
                                 register__date__lte=end).select_related("register__school_class", "student") \
            .order_by("register__date", "register__school_class__name", "student__first_name"):
        w.writerow([m.register.date.isoformat(), m.register.school_class.name, str(m.student),
                    m.get_status_display(), m.note])
    return resp


# ---------------------------------------------------------------- timetables
class SlotForm(forms.ModelForm):
    class Meta:
        model = TimetableSlot
        fields = ["day", "starts", "ends", "room"]
        widgets = {"starts": forms.TimeInput(attrs={"type": "time"}), "ends": forms.TimeInput(attrs={"type": "time"})}

    def clean(self):
        d = super().clean()
        if d.get("starts") and d.get("ends") and d["ends"] <= d["starts"]:
            self.add_error("ends", "The lesson must end after it starts.")
        return d


@staff_required
def class_timetable(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    form = SlotForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("delete"):
            if not request.POST["delete"].isdigit():
                raise Http404
            TimetableSlot.objects.filter(pk=request.POST["delete"], school_class=klass).delete()
            return redirect("attendance:class_timetable", pk=klass.pk)
        if form.is_valid():
            s = form.save(commit=False)
            s.school_class = klass
            s.save()
            return redirect("attendance:class_timetable", pk=klass.pk)
    return render(request, "attendance/class_timetable.html", {"klass": klass, "form": form,
                                                               "slots": klass.timetable.all()})


def week_for(classes):
    days = {d: [] for d, _ in TimetableSlot.Day.choices}
    for s in TimetableSlot.objects.filter(school_class__in=classes).select_related("school_class").order_by("starts"):
        days[s.day].append(s)
    return [(label, days[d]) for d, label in TimetableSlot.Day.choices if days[d] or d < 5]


@school_required
def timetable(request):
    """The week, for a student, a guardian's child, or a teacher's own classes."""
    school = request.school
    kids = list(children_of(request.user, school))
    sid = request.GET.get("student")
    who = None
    own = SchoolClass.objects.filter(school=school, teachers=request.user, is_archived=False) \
        if request.roles & {"teacher", "admin"} else SchoolClass.objects.none()
    if sid:
        if not sid.isdigit():
            raise Http404
        who = get_object_or_404(User, pk=sid)
        require(can_view_student(request.user, who, school))
    elif "student" in request.roles:
        who = request.user
    elif not own.exists() and kids:
        who = kids[0]
    # A teacher who is also a parent here sees their own teaching week first, with their children as tabs.
    classes = student_classes(who, school) if who is not None else own
    today = timezone.localdate().weekday()
    return render(request, "attendance/timetable.html", {"week": week_for(classes), "who": who, "kids": kids,
                                                         "today_label": TimetableSlot.Day(today).label if today < 6 else ""})


def todays_lessons(classes):
    wd = timezone.localdate().weekday()
    if wd > 5:
        return []
    return list(TimetableSlot.objects.filter(school_class__in=classes, day=wd).select_related("school_class")
                .order_by("starts"))
