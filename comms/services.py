"""Notifications: an in-app item for everyone concerned, plus an email where the person has an address and
has not switched email off. Emails are queued (OutgoingEmail) and sent by `manage.py send_queued_emails`,
which runs as the 'mailer' service. Push notifications to installed phone apps are a later phase."""
from django.conf import settings

from core.access import guardians_of

from .models import Notification, OutgoingEmail


def notify(users, school, kind, text, url="", about_student=None, email=True, email_subject=None):
    seen, notes, mails = set(), [], []
    for user in users:
        if user is None or user.pk in seen or not user.is_active:
            continue
        seen.add(user.pk)
        notes.append(Notification(user=user, school=school, kind=kind, text=text[:300], url=url,
                                  about_student=about_student))
        if email and user.email and user.email_notifications:
            body = (f"{text}\n\nOpen PledgePoint Edu: {settings.SITE_URL}{url}\n\n"
                    f"You get these emails because you use PledgePoint Edu at {school}. "
                    f"You can switch emails off under Me in the app.")
            mails.append(OutgoingEmail(to=user.email, subject=(email_subject or f"PledgePoint Edu: {text}")[:200],
                                       body=body))
    Notification.objects.bulk_create(notes, batch_size=500)
    OutgoingEmail.objects.bulk_create(mails, batch_size=500)
    return len(notes)


def notify_student_and_family(student, school, kind, text, url="", email=True):
    """Tell the student and every approved guardian in their Family Circle."""
    family = [student] + list(guardians_of(student, school))
    return notify(family, school, kind, text, url=url, about_student=student, email=email)
