"""Sends queued notification emails over one connection, in batches.

    python manage.py send_queued_emails          # send what's waiting, then stop
    python manage.py send_queued_emails --loop   # keep running (the 'mailer' service does this)
"""
import time
from datetime import timedelta

from django.core import mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from comms.models import OutgoingEmail

BATCH, MAX_ATTEMPTS = 100, 5


class Command(BaseCommand):
    help = "Send queued notification emails."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--interval", type=int, default=20)

    def send_batch(self):
        batch = list(OutgoingEmail.objects.filter(sent_at__isnull=True, attempts__lt=MAX_ATTEMPTS)
                     .order_by("created_at")[:BATCH])
        if not batch:
            return 0
        sent = 0
        with mail.get_connection() as conn:
            for m in batch:
                try:
                    mail.EmailMessage(m.subject, m.body, None, [m.to], connection=conn).send()
                    m.sent_at = timezone.now()
                    sent += 1
                except Exception as e:  # keep going; retried up to MAX_ATTEMPTS times
                    m.last_error = str(e)[:300]
                m.attempts += 1
                m.save(update_fields=["sent_at", "attempts", "last_error"])
        self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M} sent {sent} of {len(batch)}")
        return len(batch)

    def handle(self, *args, **opts):
        while True:
            while self.send_batch() == BATCH:
                pass
            if not opts["loop"]:
                break
            time.sleep(opts["interval"])
        OutgoingEmail.objects.filter(sent_at__lt=timezone.now() - timedelta(days=30)).delete()
