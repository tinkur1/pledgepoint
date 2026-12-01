from django.conf import settings
from django.db import models

from schools.models import SchoolClass

User = settings.AUTH_USER_MODEL


class Register(models.Model):
    """One class register for one day."""
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="registers")
    date = models.DateField()
    taken_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    taken_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("school_class", "date")]
        ordering = ["-date"]


class Mark(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        LATE = "late", "Late"
        ABSENT = "absent", "Absent"
        EXCUSED = "excused", "Absent with permission"

    register = models.ForeignKey(Register, on_delete=models.CASCADE, related_name="marks")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance_marks")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PRESENT)
    note = models.CharField(max_length=200, blank=True)
    family_notified = models.BooleanField(default=False)

    class Meta:
        unique_together = [("register", "student")]


class TimetableSlot(models.Model):
    class Day(models.IntegerChoices):
        MON = 0, "Monday"
        TUE = 1, "Tuesday"
        WED = 2, "Wednesday"
        THU = 3, "Thursday"
        FRI = 4, "Friday"
        SAT = 5, "Saturday"

    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="timetable")
    day = models.PositiveSmallIntegerField(choices=Day.choices)
    starts = models.TimeField()
    ends = models.TimeField()
    room = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["day", "starts"]
