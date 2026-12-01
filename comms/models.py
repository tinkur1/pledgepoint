from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from schools.models import School, SchoolClass

User = settings.AUTH_USER_MODEL


class Announcement(models.Model):
    class Audience(models.TextChoices):
        GUARDIANS = "guardians", "Parents and guardians"
        STUDENTS = "students", "Students"
        EVERYONE = "everyone", "Students and their parents"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="announcements")
    school_class = models.ForeignKey(SchoolClass, null=True, blank=True, on_delete=models.CASCADE,
                                     related_name="announcements",
                                     help_text="Leave empty to send to the whole school.")
    audience = models.CharField(max_length=10, choices=Audience.choices, default=Audience.GUARDIANS)
    title = models.CharField(max_length=160)
    body = models.TextField()
    requires_ack = models.BooleanField("Ask for 'I acknowledge'", default=False)
    author = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("comms:announcement_detail", args=[self.pk])


class AnnouncementReceipt(models.Model):
    """One row per recipient: delivered, then seen, then (if asked) acknowledged."""
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="receipts")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="announcement_receipts")
    seen_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("announcement", "user")]


class Thread(models.Model):
    """A private conversation about one student between school staff and that student's guardians."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="threads")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="threads_about")
    subject = models.CharField(max_length=160)
    participants = models.ManyToManyField(User, related_name="threads")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.subject

    def get_absolute_url(self):
        return reverse("comms:thread_detail", args=[self.pk])


class Message(models.Model):
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class MessageSeen(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="seen_by")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    seen_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("message", "user")]


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=30)
    text = models.CharField(max_length=300)
    url = models.CharField(max_length=300, blank=True)
    about_student = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at"])]


class OutgoingEmail(models.Model):
    """Notification emails wait here and are sent by the mailer process, so a notice to a whole school never
    holds up the teacher's page (or times out)."""
    to = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)

    class Meta:
        indexes = [models.Index(fields=["sent_at", "attempts"])]
