from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from schools.models import Term

from .models import Mark


def current_term(school, on=None):
    on = on or timezone.localdate()
    return Term.objects.filter(school=school, starts_on__lte=on, ends_on__gte=on).first() or \
        Term.objects.filter(school=school, starts_on__lte=on).order_by("-starts_on").first()


def period_for(school, term=None):
    term = term or current_term(school)
    if term:
        return term.starts_on, min(term.ends_on, timezone.localdate()), term
    today = timezone.localdate()
    return today - timedelta(days=90), today, None


def summary(student, school, start, end):
    """Days present / late / absent for one student across all their registers in this school."""
    qs = Mark.objects.filter(student=student, register__school_class__school=school,
                             register__date__gte=start, register__date__lte=end)
    counts = qs.aggregate(
        present=Count("pk", filter=Q(status=Mark.Status.PRESENT)),
        late=Count("pk", filter=Q(status=Mark.Status.LATE)),
        absent=Count("pk", filter=Q(status=Mark.Status.ABSENT)),
        excused=Count("pk", filter=Q(status=Mark.Status.EXCUSED)),
        total=Count("pk"))
    attended = counts["present"] + counts["late"]
    counts["percent"] = round(attended / counts["total"] * 100) if counts["total"] else None
    counts["recent_absences"] = list(qs.filter(status__in=[Mark.Status.ABSENT, Mark.Status.LATE, Mark.Status.EXCUSED])
                                     .select_related("register__school_class").order_by("-register__date")[:8])
    return counts
