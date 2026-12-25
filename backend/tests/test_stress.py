from decimal import Decimal

from app.core.facts import RoomInfo
from app.fraud.base import FraudSignal
from app.pipeline.stress import stress_test
from app.rules.engine import adjudicate
from tests.test_rules import CLM003
from tests.test_rules import facts as _facts


def facts(*a, **k):
    f = _facts(*a, **k)
    for li in f.line_items:          # categorised from the dictionary, as the real pipeline does for these lines
        li.category_source = "dictionary"
    return f


def test_fraud_flags_alone_do_not_make_an_open_question():
    """Trials are priced with the same flags as the real decision, so a flagged claim is not 'unstable' by itself."""
    f = facts("smart", 1000000, CLM003, room=RoomInfo(rate_per_day=Decimal(18000), days=6))
    flags = [FraudSignal(flag="total_mismatch", detector="total_mismatch", message="x")]
    base = adjudicate(f, flags)
    assert base.decision == "query"
    st = stress_test(f, base, flags=flags)
    assert st["stable"], st["alternatives"]


def test_room_days_question_is_plain_and_explains_the_effect():
    f = facts("smart", 1000000, CLM003, room=RoomInfo(rate_per_day=Decimal(18000), days=4))   # dates give 6 days
    base = adjudicate(f)
    st = stress_test(f, base)
    assert not st["stable"]
    a = next(x for x in st["alternatives"] if x["label"] == "room_days")
    assert a["title"] == "Confirm the number of room days"
    assert "4 room day(s)" in a["question"] and "give 6" in a["question"] and "payable amount would" in a["question"]
    assert a["check"].startswith("Compare the room-rent line")
