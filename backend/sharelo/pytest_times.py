"""Ticket 089: writes the set-up time of each test into the JUnit report, whose own `time` is
set-up, test and tear-down in one. scripts/test_times.py reads both."""

import pytest


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    if call.when == "setup":
        item.user_properties.append(("setup", f"{call.duration:.3f}"))
    return (yield)
