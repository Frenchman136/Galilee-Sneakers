from django.core.management.base import BaseCommand

from core.models import Message
from core.notify import send_message


class Command(BaseCommand):
    help = "Send a test email: python manage.py test_email you@example.com"

    def add_arguments(self, parser):
        parser.add_argument("to")

    def handle(self, *args, to, **opts):
        msg = send_message(Message.EMAIL, to, "This is a test email from your shop. If you can read it, email works.",
                           subject="Test email")
        if msg.status == "sent":
            self.stdout.write(self.style.SUCCESS(f"Sent to {to}. Check the inbox (and spam)."))
        else:
            self.stdout.write(self.style.ERROR(f"{msg.status}: {msg.error}"))