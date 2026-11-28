from django.core.management.base import BaseCommand

from accounts.push.keys import generate


class Command(BaseCommand):
    help = "Print a new VAPID key pair as .env lines (docs/ops.md 'Push notifications'). Run once."

    def handle(self, *args, **options):
        public, private = generate()
        self.stdout.write(f"VAPID_PUBLIC_KEY={public}\nVAPID_PRIVATE_KEY={private}")
