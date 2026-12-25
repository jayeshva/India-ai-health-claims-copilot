"""Runtime settings an admin changes from the UI, stored in the settings table as {"v": value}."""
from ..db import session
from ..models import Setting


def get(key: str, default=None):
    with session() as s:
        row = s.get(Setting, key)
        return row.value.get("v") if row else default


def put(key: str, value) -> None:
    with session() as s:
        row = s.get(Setting, key)
        if row:
            row.value = {"v": value}
        else:
            s.add(Setting(key=key, value={"v": value}))

