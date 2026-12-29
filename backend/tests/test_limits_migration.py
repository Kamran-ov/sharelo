"""Ticket 084, KEY 1: the migration marks every account that exists, and no later one."""

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from accounts.models import Profile
from accounts.services.auth import register


@pytest.mark.serial  # migrates the shared test database back and forth
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_the_migration_marks_every_account_that_exists():
    executor = MigrationExecutor(connection)
    old = [("accounts", "0012_payment_details")]
    executor.migrate(old)
    apps = executor.loader.project_state(old).apps
    for n in range(3):
        user = get_user_model().objects.create_user(username=f"old{n}@example.com")
        apps.get_model("accounts", "Profile").objects.create(user_id=user.pk, display_name="Old")

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    later = register("later@example.com", "correct-horse-battery-9", "Later")
    assert later.no_limits == ""
    others = Profile.objects.exclude(pk=later.pk)
    assert list(others.values_list("no_limits", flat=True)) == ["before_084"] * 3
