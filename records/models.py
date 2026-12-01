from django.conf import settings
from django.db import models

from schools.models import School, Term

User = settings.AUTH_USER_MODEL


class StudentActivity(models.Model):
    """What a student takes part in or has achieved beyond marks: sport, clubs, leadership roles, awards."""

    class Kind(models.TextChoices):
        SPORT = "sport", "Sport"
        CLUB = "club", "Club or society"
        LEADERSHIP = "leadership", "Leadership role"
        AWARD = "award", "Award"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="student_activities")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="activities")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=120, help_text="e.g. Football, Debate club, Class monitor, Prefect, Best in Mathematics")
    detail = models.CharField(max_length=200, blank=True, help_text="e.g. Captain, Under-16 team; Form 3 Blue; 1st place")
    term = models.ForeignKey(Term, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    year = models.PositiveIntegerField()
    added_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "kind", "title"]
        verbose_name_plural = "student activities"

    def __str__(self):
        return f"{self.title} ({self.year})"
