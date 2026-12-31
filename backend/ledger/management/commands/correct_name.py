from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Member
from ledger.services import groups


class Command(BaseCommand):
    help = (
        "A person asks to have their name corrected (090, docs/ops.md 'A request about personal "
        "data'). --find lists names; --member or --email with --to changes one."
    )

    def add_arguments(self, parser):
        which = parser.add_mutually_exclusive_group(required=True)
        which.add_argument("--find", help="part of a name")
        which.add_argument("--member", type=int, help="the number --find prints")
        which.add_argument("--email", help="an account: its name, in all its groups too")
        parser.add_argument("--to", help="the new name")

    def handle(self, *args, **options):
        if options["find"]:
            return self.find(options["find"])
        if options["to"] is None:
            raise CommandError("--to is missing")
        try:
            changed = groups.correct_name(
                options["to"], member_id=options["member"], email=options["email"] or ""
            )
        except LedgerError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"names changed: {changed}")

    def find(self, text: str) -> None:
        accounts = Profile.objects.filter(display_name__icontains=text).select_related("user")
        for p in accounts.order_by("pk"):
            self.stdout.write(f"account {p.user.email}: {p.display_name}")
        members = Member.objects.filter(
            Q(display_name__icontains=text) | Q(profile__in=accounts)
        ).select_related("group")
        for m in members.order_by("group_id", "pk"):
            self.stdout.write(f"member {m.pk}: {m.display_name}, in group {m.group.name!r}")
