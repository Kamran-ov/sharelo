"""Home belongs to a viewer (063). Tests written before that read "the" Home of a group; for a
household whose partners linked the same trips, its first profile sees exactly those figures."""

from accounts.models import Profile
from ledger.models import Group


def viewer_of(main_group: Group) -> Profile:
    return Profile.objects.filter(main_group=main_group).order_by("id")[0]
