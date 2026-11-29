import psycopg
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from psycopg import sql

from sharelo import run_guard
from sharelo.e2e import is_e2e_database, worker_database_name


class Command(BaseCommand):
    help = (
        "Create the *_e2e database if it is missing, then migrate it; with --workers N, "
        "also (re)create one clone per Playwright worker from it."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--workers",
            type=int,
            default=0,
            help="clone the migrated database into N worker databases (ticket 034)",
        )

    def handle(self, *args, **options):
        if not settings.E2E:
            raise CommandError("e2e_prepare only runs with E2E=1")
        cfg = connection.settings_dict
        name = cfg["NAME"]
        if not is_e2e_database(name):
            raise CommandError(f"database {name!r} does not end in '_e2e'")
        if options["workers"] < 0:
            raise CommandError("--workers must be 0 or more")
        # Every name is checked before the first statement: a refusal never follows a DROP.
        try:
            workers = [worker_database_name(name, n) for n in range(options["workers"])]
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc
        if not all(is_e2e_database(w) for w in workers):
            raise CommandError(f"refusing worker databases {workers!r}")
        # 037: another `make e2e` holding these databases would be cut off by the DROP … WITH
        # (FORCE) below. Checked before Django connects, so no session here is our own.
        exact, pattern = run_guard.e2e_names(name)
        message = run_guard.check(cfg, exact, pattern, "e2e run")
        if message:
            raise CommandError(message)

        def admin() -> psycopg.Connection:
            return psycopg.connect(
                dbname="postgres",
                user=cfg["USER"],
                password=cfg["PASSWORD"],
                host=cfg["HOST"],
                port=cfg["PORT"],
                autocommit=True,
            )

        try:
            with admin() as conn:
                exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
                if exists.fetchone() is None:
                    conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        except psycopg.errors.InsufficientPrivilege as exc:
            raise CommandError(
                f"role {cfg['USER']!r} cannot create databases; run: createdb {name}"
            ) from exc
        call_command("migrate", interactive=False, verbosity=0)
        self.stdout.write(f"{name} ready")
        if not workers:
            return
        # A template must have no other session; ours is the only one, so close it first.
        connection.close()
        with admin() as conn:
            for worker in workers:
                ident = sql.Identifier(worker)
                conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(ident))
                conn.execute(
                    sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(ident, sql.Identifier(name))
                )
                self.stdout.write(f"{worker} ready")
