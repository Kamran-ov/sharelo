import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from accounts.models import NoLimits
from accounts.services import auth
from ledger.errors import LedgerError


class Command(BaseCommand):
    help = (
        "Create an account with a profile, whatever REGISTRATION_OPEN says (docs/ops.md). "
        "Password from SHARELO_PASSWORD, else prompted twice."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True, help="display name")
        parser.add_argument(
            "--superuser", action="store_true", help="also allow /admin (staff + superuser)"
        )

    def handle(self, *args, **options):
        password = os.environ.get("SHARELO_PASSWORD", "")
        if not password:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Password (again): "):
                raise CommandError("passwords do not match")
        try:
            # The same service as the API, so validation and the Profile are identical.
            profile = auth.register(options["email"], password, options["name"])
        except LedgerError as exc:
            raise CommandError(str(exc)) from exc
        # The operator made it, so it has no limits and needs no confirmed address (084).
        profile.no_limits = NoLimits.OPERATOR
        profile.save(update_fields=["no_limits"])
        user = profile.user
        if options["superuser"]:
            user.is_staff = True
            user.is_superuser = True
            user.save(update_fields=["is_staff", "is_superuser"])
        self.stdout.write(
            f"created {user.email} ({profile.display_name})"
            + (", superuser" if options["superuser"] else "")
        )
