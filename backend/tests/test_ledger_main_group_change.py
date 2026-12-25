"""Choosing the main group (ticket 051 §2, ADR 016): only the chooser's row and links move, the
new main group's link is turned around, one profile-row lock serialises every link write."""

import datetime
import threading

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import Profile
from ledger.models import Category, Group, GroupLink, Member
from ledger.services import analytics, groups, home
from ledger.services.expenses import create_expense_from_preset
from tests.home_viewer import viewer_of

pytestmark = pytest.mark.django_db

D = datetime.date
DAY = D(2026, 10, 2)
WIDE = (D(2026, 1, 1), D(2026, 12, 31))


def make_profile(name: str) -> Profile:
    user = get_user_model().objects.create_user(username=name.lower())
    return Profile.objects.create(user=user, display_name=name)


def member(group: Group, profile: Profile) -> Member:
    return Member.objects.get(group=group, profile=profile)


def spend(group: Group, payer: Member, cents: int, member_ids=None):
    return create_expense_from_preset(
        group,
        preset="equal",
        payer_id=payer.id,
        member_ids=member_ids,
        description="x",
        amount_cents=cents,
        currency=group.currency,
        date=DAY,
        category=Category.objects.get(name="Groceries"),
    )


def links_of(profile: Profile) -> list[tuple]:
    return sorted(
        GroupLink.objects.filter(profile=profile).values_list(
            "id", "sub_group_id", "main_group_id", "active"
        )
    )


def fresh(profile: Profile) -> Profile:
    return Profile.objects.get(pk=profile.pk)


class World:
    """Kamran and Cami share Home H; both are in trip T (linked into H); Kamran alone is in T2."""

    def __init__(self):
        self.kamran, self.cami = make_profile("Kamran"), make_profile("Cami")
        self.h = groups.create_group(self.kamran, "Home", "EUR", as_main=True)
        groups.join_group_by_token(self.h.share_token, "Cami", self.cami, as_main=True)
        self.t = groups.create_group(self.kamran, "Trip", "EUR")
        groups.join_group_by_token(self.t.share_token, "Cami", self.cami)
        self.t2 = groups.create_group(self.kamran, "Trip 2", "EUR")
        self.kamran = fresh(self.kamran)
        self.cami = fresh(self.cami)


@pytest.fixture
def w():
    return World()


def test_changing_main_group_moves_only_the_viewers_links(w):
    cami_before = (fresh(w.cami).main_group_id, links_of(w.cami))
    assert cami_before[1], "Cami has a link to compare"

    groups.set_main_group(w.kamran, w.t2)

    assert fresh(w.kamran).main_group_id == w.t2.id
    kamran_links = GroupLink.objects.filter(profile=w.kamran)
    assert {link.main_group_id for link in kamran_links} == {w.t2.id}
    assert {link.sub_group_id for link in kamran_links} == {w.t.id, w.h.id}
    assert (fresh(w.cami).main_group_id, links_of(w.cami)) == cami_before


def test_first_main_group_links_every_other_group_of_the_profile(w):
    lone = make_profile("Lone")
    groups.join_group_by_token(w.h.share_token, "Lone", lone)
    groups.join_group_by_token(w.t.share_token, "Lone", lone)
    assert fresh(lone).main_group_id is None
    assert links_of(lone) == []

    groups.set_main_group(lone, w.h)

    assert fresh(lone).main_group_id == w.h.id
    assert [(s, m, a) for _, s, m, a in links_of(lone)] == [(w.t.id, w.h.id, True)]


def test_changing_main_group_turns_the_new_mains_link_around_into_the_old_main(w):
    link = GroupLink.objects.get(profile=w.kamran, sub_group=w.t)
    groups.set_link_active(w.kamran, w.t, False)  # unlinked first: the turned link is active

    groups.set_main_group(w.kamran, w.t)

    link.refresh_from_db()
    assert (link.sub_group_id, link.main_group_id, link.active) == (w.h.id, w.t.id, True)
    assert not GroupLink.objects.filter(profile=w.kamran, sub_group=w.t).exists()
    assert GroupLink.objects.filter(profile=w.kamran).count() == 2  # T2 and the turned one


def test_changing_main_group_keeps_each_links_active_flag(w):
    u = groups.create_group(w.kamran, "Unlinked", "EUR")
    groups.set_link_active(w.kamran, u, False)

    groups.set_main_group(w.kamran, w.t2)

    found = {
        s: (m, a)
        for s, m, a in GroupLink.objects.filter(profile=w.kamran).values_list(
            "sub_group_id", "main_group_id", "active"
        )
    }
    assert found == {
        w.t.id: (w.t2.id, True),
        u.id: (w.t2.id, False),
        w.h.id: (w.t2.id, True),  # created for the old main group (T2 had no link to turn)
    }


def _assert_lock_before_link_write(queries) -> None:
    sqls = [q["sql"] for q in queries]
    locks = [i for i, s in enumerate(sqls) if 'FROM "accounts_profile"' in s and "FOR UPDATE" in s]
    writes = [
        i
        for i, s in enumerate(sqls)
        if s.startswith(('INSERT INTO "ledger_grouplink"', 'UPDATE "ledger_grouplink"'))
    ]
    assert writes, "the path wrote no link"
    assert locks and locks[0] < writes[0], sqls


def test_every_link_path_locks_the_profile_row(w):
    oslo = groups.create_group(w.cami, "Oslo", "EUR")
    pisa = groups.create_group(w.cami, "Pisa", "EUR")
    lima = groups.create_group(w.cami, "Lima", "EUR")
    nice = groups.create_group(w.cami, "Nice", "EUR")
    seat = groups.add_placeholder_member(pisa, "Kam", member(pisa, w.cami))
    guest = groups.join_group_by_token(lima.share_token, "Kam guest")

    paths = {
        "create_group": lambda: groups.create_group(w.kamran, "New", "EUR"),
        "join_group_by_token": lambda: groups.join_group_by_token(
            oslo.share_token, "Kamran", w.kamran
        ),
        "claim_member": lambda: groups.claim_member(pisa.share_token, seat.id, [], w.kamran),
        "adopt_guest_members": lambda: groups.adopt_guest_members(w.kamran, [guest.id]),
        "add_profile_member": lambda: groups.add_profile_member(
            nice, w.kamran, member(nice, w.cami)
        ),
        "set_main_group": lambda: groups.set_main_group(w.kamran, w.t2),
    }
    for name, call in paths.items():
        with CaptureQueriesContext(connection) as ctx:
            call()
        try:
            _assert_lock_before_link_write(ctx.captured_queries)
        except AssertionError as exc:
            raise AssertionError(f"{name}: {exc}") from exc


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_join_committed_after_a_main_group_change_links_to_the_new_main():
    w = World()
    other = groups.create_group(w.cami, "Other", "EUR")
    stale = fresh(w.kamran)  # loaded before the change: main group H
    a_locked, release = threading.Event(), threading.Event()
    errors: list[str] = []

    def change():
        try:
            with transaction.atomic():
                groups.set_main_group(fresh(w.kamran), w.t2)
                a_locked.set()
                release.wait(timeout=30)
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            a_locked.set()
            connection.close()

    def join():
        try:
            groups.join_group_by_token(other.share_token, "Kamran", stale)
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            connection.close()

    a = threading.Thread(target=change)
    b = threading.Thread(target=join)
    a.start()
    assert a_locked.wait(timeout=30)
    b.start()
    b.join(timeout=2)
    waited = b.is_alive()  # the join is blocked on the profile row A holds
    release.set()
    a.join(timeout=30)
    b.join(timeout=30)
    assert not a.is_alive() and not b.is_alive()
    assert errors == []
    assert waited
    link = GroupLink.objects.get(profile=w.kamran, sub_group=other)
    assert link.main_group_id == w.t2.id
    assert fresh(w.kamran).main_group_id == w.t2.id


def test_home_reads_ignore_a_link_to_a_group_that_is_no_longer_the_persons_home(w):
    groups.set_main_group(w.kamran, w.t2)
    stray = Group.objects.create(name="Stray", currency="EUR")
    kam = Member.objects.create(group=stray, display_name="Kamran", profile=w.kamran)
    GroupLink.objects.create(profile=w.kamran, sub_group=stray, main_group=w.h, active=True)
    spend(stray, kam, 7000)

    assert stray.id not in {t.group_id for t in home.linked_trips(w.h, viewer=viewer_of(w.h))}
    by_member = home.home_spending_by_member(w.h, *WIDE, viewer=viewer_of(w.h))
    assert by_member[member(w.h, w.kamran).id] == 0


def test_main_group_round_trip_never_links_a_group_to_itself(w):
    before = {link.id for link in GroupLink.objects.filter(profile=w.kamran)}
    for target in (w.t, w.h):
        groups.set_main_group(w.kamran, target)
        main_id = fresh(w.kamran).main_group_id
        assert main_id == target.id
        for link in GroupLink.objects.filter(profile=w.kamran):
            assert link.sub_group_id != main_id
            assert link.main_group_id == main_id
    after = list(GroupLink.objects.filter(profile=w.kamran).values_list("id", "sub_group_id"))
    assert {i for i, _ in after} == before
    assert {s for _, s in after} == {w.t.id, w.t2.id}


def test_making_the_current_main_group_main_writes_nothing(w):
    links_before = links_of(w.kamran)
    with CaptureQueriesContext(connection) as ctx:
        result = groups.set_main_group(w.kamran, w.h)
    writes = [
        q["sql"]
        for q in ctx.captured_queries
        if q["sql"].startswith(("INSERT", "UPDATE", "DELETE"))
    ]
    assert writes == []
    assert result.main_group_id == w.h.id
    assert links_of(w.kamran) == links_before


def test_home_analytics_follow_the_new_main_group(w):
    kh, ch = member(w.h, w.kamran), member(w.h, w.cami)
    kt, ct = member(w.t, w.kamran), member(w.t, w.cami)
    kt2 = member(w.t2, w.kamran)
    spend(w.h, kh, 1000, [kh.id, ch.id])  # Kamran 500
    spend(w.t, kt, 3000, [kt.id, ct.id])  # Kamran 1500
    spend(w.t2, kt2, 700)  # Kamran 700

    groups.set_main_group(w.kamran, w.t2)

    client = APIClient()
    client.force_login(w.kamran.user)
    res = client.get("/api/home/analytics/", {"by": "category", "from": "2026-10-01"})
    assert res.status_code == 200, res.content
    expected = (
        analytics.spending_total(w.t2, *WIDE, profiles_only=True)
        + analytics.spending_total(w.h, *WIDE, member=kh)
        + analytics.spending_total(w.t, *WIDE, member=kt)
    )
    assert res.json()["total_cents"] == expected == 700 + 500 + 1500
    # Cami's Home is unchanged: H's own part, her half of T, and no longer anything of Kamran's T.
    assert (
        sum(home.home_spending_by_member(w.h, *WIDE, viewer=viewer_of(w.h)).values()) == 1000 + 1500
    )


def test_make_main_refuses_a_guest(world):
    res = world.guest_client().post(f"/api/groups/{world.rome.id}/make-main")
    assert (res.status_code, res.json()["code"]) == (401, "not_authenticated")
    assert fresh(world.a).main_group_id == world.home.id


def test_make_main_sets_the_main_group(world, api_a):
    res = api_a.post(f"/api/groups/{world.rome.id}/make-main")
    assert res.status_code == 200, res.content
    assert res.json() == {"main_group_id": world.rome.id}
    assert fresh(world.a).main_group_id == world.rome.id
    assert fresh(world.b).main_group_id == world.home.id
    me = api_a.get("/api/groups/").json()
    assert {g["id"]: g["is_main"] for g in me}[world.rome.id] is True


def test_make_main_refuses_a_group_the_profile_is_not_in(world, api_c):
    res = api_c.post(f"/api/groups/{world.rome.id}/make-main")
    assert (res.status_code, res.json()["code"]) == (404, "not_found")
    assert fresh(world.c).main_group_id is None
