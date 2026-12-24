import os

MAX_PENDING = 3          # requests one user may have waiting
REQUEST_HOURS = 12       # a request expires after this
REMINDER_HOURS = 24      # nudge a counselor who has not replied
HISTORY_LIMIT = 20
MAX_SPOTS = 10


def admin_ids() -> set[str]:
    ids = {os.environ.get("SUPER_ADMIN_ID", "439115108")}
    for name in ("ADMIN_IDS", "ADMIN_ID"):
        ids.update(x.strip() for x in os.environ.get(name, "").split(",") if x.strip().isdigit())
    return ids


def super_admin_id() -> str:
    return os.environ.get("SUPER_ADMIN_ID", "439115108")
