"""TRV-08: plazos por plan, gracia al bajar de plan y tarea de retención."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app import plans
from scripts.audit_retention import ClientPolicy, Engine, purge

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)


def test_plan_retention_and_unknown_plan_never_deletes():
    assert plans.retention_days(plans.BASIC) == 30
    assert plans.retention_days(plans.PROFESSIONAL) == 365
    assert plans.retention_days("OTRO") is None and plans.retention_days(None) is None
    assert plans.has_feature(plans.PROFESSIONAL, plans.AUDIT_EXPORT)
    assert not plans.has_feature(plans.BASIC, plans.AUDIT_EXPORT)


def test_downgrade_keeps_previous_period_during_grace():
    hold_days, hold_until = plans.retention_hold_after_change(plans.PROFESSIONAL, None, None, plans.BASIC, NOW)
    assert (hold_days, hold_until) == (365, NOW + timedelta(days=30))
    during = NOW + timedelta(days=29)
    after = NOW + timedelta(days=30)
    assert plans.effective_retention_days(plans.BASIC, hold_days, hold_until, during) == 365
    assert plans.effective_retention_days(plans.BASIC, hold_days, hold_until, after) == 30


def test_upgrade_cancels_grace_and_a_running_grace_is_not_extended():
    hold = plans.retention_hold_after_change(plans.PROFESSIONAL, None, None, plans.BASIC, NOW)
    assert plans.retention_hold_after_change(plans.BASIC, *hold, plans.PROFESSIONAL, NOW) == (None, None)
    assert plans.retention_hold_after_change(plans.BASIC, None, None, plans.PROFESSIONAL, NOW) == (None, None)
    later = NOW + timedelta(days=10)
    # Sin subida real y con gracia vigente mayor, se conserva la misma fecha límite.
    assert plans.retention_hold_after_change(plans.BASIC, *hold, plans.BASIC, later) == hold


class FakeEngine:
    def __init__(self, failing=None):
        self.calls = []
        self.failing = failing

    def request(self, url, user, password, method="GET", body=None, timeout=10):
        self.calls.append((url, user, body))
        if self.failing and self.failing in str(body):
            return 503, {}
        return 200, {"deleted": 4, "count": 7}


def test_purge_applies_each_company_period_and_the_global_period():
    fake = FakeEngine()
    basic, pro, unknown = (ClientPolicy(uuid4(), plan, None, None)
                           for plan in (plans.BASIC, plans.PROFESSIONAL, "OTRO"))
    results = purge(Engine("http://motor", "TEST", fake.request), [basic, pro, unknown], NOW)
    by_client = {item.client_id: item for item in results}
    assert by_client[basic.id].retention_days == 30 and by_client[basic.id].deleted == 4
    assert by_client[pro.id].retention_days == 365
    assert by_client[unknown.id].outcome == "skipped"  # Plan desconocido: no borra.
    assert by_client[None].retention_days == plans.GLOBAL_RETENTION_DAYS
    assert all(user == "audit_retention" for _, user, _ in fake.calls)
    assert all("_delete_by_query" in url for url, _, _ in fake.calls)
    assert len(fake.calls) == 3
    basic_body = next(body for _, _, body in fake.calls if str(basic.id) in str(body))
    basic_filter = basic_body["query"]["bool"]["filter"]
    assert basic_filter[0] == {"term": {"client_id": str(basic.id)}}
    assert basic_filter[1]["range"]["occurred_at"]["lt"].startswith((NOW - timedelta(days=30)).date().isoformat())
    global_query = fake.calls[-1][2]["query"]["bool"]
    assert global_query["must_not"] == [{"exists": {"field": "client_id"}}]


def test_grace_period_is_applied_by_the_purge():
    fake = FakeEngine()
    policy = ClientPolicy(uuid4(), plans.BASIC, 365, NOW + timedelta(days=5))
    item = purge(Engine("http://motor", "TEST", fake.request), [policy], NOW)[0]
    assert item.retention_days == 365


def test_failure_in_one_company_does_not_stop_the_others():
    failing, other = uuid4(), uuid4()
    fake = FakeEngine(failing=str(failing))
    results = purge(Engine("http://motor", "TEST", fake.request),
                    [ClientPolicy(failing, plans.BASIC, None, None), ClientPolicy(other, plans.BASIC, None, None)], NOW)
    outcomes = {item.client_id: item.outcome for item in results}
    assert outcomes == {failing: "error", other: "success", None: "success"}


def test_dry_run_only_counts():
    fake = FakeEngine()
    results = purge(Engine("http://motor", "TEST", fake.request), [ClientPolicy(uuid4(), plans.BASIC, None, None)],
                    NOW, dry_run=True)
    assert all(url.endswith("/_count") for url, _, _ in fake.calls)
    assert results[0].deleted == 7


@pytest.mark.parametrize("response", [(500, {}), (200, {"failures": [{"shard": 0}], "deleted": 1})])
def test_engine_rejects_failed_deletions(response):
    engine = Engine("http://motor", "TEST", lambda *args, **kwargs: response)
    with pytest.raises(RuntimeError):
        engine.delete({"match_all": {}})
