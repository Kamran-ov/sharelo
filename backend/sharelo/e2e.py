"""Guards for E2E mode, kept pure so tests can call them without re-importing settings."""

from django.core.exceptions import ImproperlyConfigured

E2E_HOSTS = {"localhost", "127.0.0.1"}
E2E_DB_SUFFIX = "_e2e"


def is_e2e_database(name: str) -> bool:
    return name.endswith(E2E_DB_SUFFIX)


def worker_database_name(base: str, worker: int) -> str:
    """Playwright worker N's database (034): the worker goes before the suffix, so the
    unchanged `_e2e` guard applies to every derived name. `sharelo_e2e`, 0 -> `sharelo_w0_e2e`."""
    if not is_e2e_database(base):
        raise ImproperlyConfigured(
            f"worker databases derive from a *{E2E_DB_SUFFIX} name, got {base!r}"
        )
    if isinstance(worker, bool) or not isinstance(worker, int) or worker < 0:
        raise ImproperlyConfigured(f"worker must be a non-negative integer, got {worker!r}")
    return f"{base[: -len(E2E_DB_SUFFIX)]}_w{worker}{E2E_DB_SUFFIX}"


def parse_worker(raw: str) -> int:
    """E2E_WORKER / --worker text -> int; anything but plain digits refuses."""
    if not raw.isdigit():
        raise ImproperlyConfigured(f"E2E_WORKER must be a non-negative integer, got {raw!r}")
    return int(raw)


def check_e2e_settings(database_name: str, allowed_hosts_env: str | None) -> None:
    """E2E=1 must never serve a dev database or a deployed host name."""
    if not is_e2e_database(database_name):
        raise ImproperlyConfigured(
            f"E2E=1 needs a database whose name ends in {E2E_DB_SUFFIX!r}, got {database_name!r}"
        )
    hosts = {h for h in (allowed_hosts_env or "").split(",") if h}
    if hosts - E2E_HOSTS:
        raise ImproperlyConfigured(f"E2E=1 allows only {sorted(E2E_HOSTS)}, got {sorted(hosts)}")
