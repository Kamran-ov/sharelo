"""Stand-ins for the rate downloads (049); no test reaches the network."""

import re
import urllib.error

from ledger.services import rate_sources


class Provider:
    """The secondary provider: `values[date][code] = "raw JSON number"`. Records every URL."""

    def __init__(self, monkeypatch, values=None, *, down_hosts=(), clock=None, cost=0.0):
        self.values = values or {}
        self.down_hosts = down_hosts
        self.urls: list[str] = []
        self.timeouts: list[float] = []
        self.clock, self.cost = clock, cost
        monkeypatch.setattr(rate_sources, "_open", self.open)

    def open(self, url: str, timeout: float, deadline) -> bytes:
        self.urls.append(url)
        self.timeouts.append(timeout)
        if self.clock is not None:
            self.clock.now += self.cost
            rate_sources.remaining(deadline)  # what the real `_open` does after the body
        if any(h in url for h in self.down_hosts):
            raise urllib.error.URLError("down")
        day = re.search(r"(\d{4}-\d{2}-\d{2})", url).group(1)
        if day not in self.values:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        eur = ",".join(f'"{code.lower()}":{value}' for code, value in self.values[day].items())
        return f'{{"date":"{day}","eur":{{{eur}}}}}'.encode()

    def days(self) -> list[str]:
        return sorted({re.search(r"(\d{4}-\d{2}-\d{2})", u).group(1) for u in self.urls})


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now
