import os
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from schools.models import SchoolClass, Topic

User = settings.AUTH_USER_MODEL


def _stored_path(instance, filename, kind):
    ext = os.path.splitext(filename)[1].lower()[:10]
    return f"school-{instance.school_id_for_storage()}/{kind}/{uuid.uuid4().hex}{ext}"


def homework_path(instance, filename):
    return _stored_path(instance, filename, "homework")


def submission_path(instance, filename):
    return _stored_path(instance, filename, "submissions")


def library_path(instance, filename):
    return _stored_path(instance, filename, "library")


class StoredFileMixin(models.Model):
    """Every uploaded file records its size and school so hosting usage can be billed per school."""
    original_name = models.CharField(max_length=255, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)

    class Meta:
        abstract = True

    def capture_file_meta(self, field="file"):
        f = getattr(self, field)
        if f and hasattr(f, "size"):
            self.size_bytes = f.size or 0
            if not self.original_name:
                self.original_name = os.path.basename(getattr(f, "name", ""))[:255]


class Homework(models.Model):
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="homework")
    title = models.CharField(max_length=160)
    instructions = models.TextField(blank=True)
    due_at = models.DateTimeField()
    max_mark = models.PositiveIntegerField(null=True, blank=True, help_text="Leave blank for comment-only work.")
    topics = models.ManyToManyField(Topic, blank=True, related_name="homework")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-due_at"]
        verbose_name_plural = "homework"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("learning:homework_detail", args=[self.pk])

    @property
    def is_overdue(self):
        return timezone.now() > self.due_at


class HomeworkAttachment(StoredFileMixin):
    homework = models.ForeignKey(Homework, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=homework_path)

    def school_id_for_storage(self):
        return self.homework.school_class.school_id


class Submission(models.Model):
    class State(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        RETURNED = "returned", "Marked"

    homework = models.ForeignKey(Homework, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="submissions")
    text = models.TextField(blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.SUBMITTED)
    submitted_at = models.DateTimeField(default=timezone.now)
    mark = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    teacher_comment = models.TextField(blank=True)
    marked_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    marked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("homework", "student")]
        ordering = ["-submitted_at"]

    @property
    def is_late(self):
        return self.submitted_at > self.homework.due_at

    @property
    def percent(self):
        if self.mark is None or not self.homework.max_mark:
            return None
        return round(float(self.mark) / self.homework.max_mark * 100)


class SubmissionFile(StoredFileMixin):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to=submission_path)

    def school_id_for_storage(self):
        return self.submission.homework.school_class.school_id

    @property
    def is_image(self):
        return os.path.splitext(self.file.name)[1].lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"}


class LibraryItem(StoredFileMixin):
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="library")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to=library_path, blank=True)
    link = models.URLField(blank=True, help_text="Or a link, e.g. a video")
    topics = models.ManyToManyField(Topic, blank=True, related_name="library_items")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def school_id_for_storage(self):
        return self.school_class.school_id

    @property
    def kind(self):
        if self.link and not self.file:
            return "link"
        ext = os.path.splitext(self.file.name or "")[1].lower()
        if ext in {".pdf"}:
            return "pdf"
        if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            return "image"
        if ext in {".mp3", ".m4a", ".ogg", ".wav"}:
            return "audio"
        if ext in {".mp4", ".webm", ".mov"}:
            return "video"
        return "file"
