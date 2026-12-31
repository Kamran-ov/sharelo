from django.core.management.base import BaseCommand

from sharelo.demo import demos


class Command(BaseCommand):
    help = "Every ten minutes: drop demos that ended, and make the day's data for new ones (085)."

    def handle(self, *args, **options):
        ended = demos.clean_up()
        demos.prepare()
        if ended:
            self.stdout.write(f"demos ended: {ended}")
