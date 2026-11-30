# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import pytest

from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoError
from ansible_collections.dateo.testudo.plugins.module_utils.write import Writer

ZONE = {"id": "z1", "name": "dmz", "default_action": "drop"}
PENDING = {"Testudo-Pending": "7", "Testudo-Confirm-By": "2026-11-30T19:00:00Z", "ETag": '"3"'}


def status(index, actor="ansible"):
    return {"pending": {"index": index, "actor": actor, "deadline": "2026-11-30T19:00:00Z"}, "index": index}


def test_applied_directly_needs_no_confirm(api):
    c, fake, _clock = api([("POST", "zones", 201, {"Testudo-Applied-Directly": "7", "ETag": '"1"'}, ZONE)])
    r = Writer(c).create("zones", ZONE)
    assert r.applied_directly and r.version == 1 and r.object == ZONE
    assert r.result() == {"apply": {"applied_directly": True}}
    assert fake.done()


def test_pending_is_confirmed_when_ours(api):
    c, fake, _clock = api([
        ("PUT", "zones/z1", 200, PENDING, ZONE),
        ("GET", "apply", 200, {}, status(7)),
        ("POST", "apply/confirm", 204, {}, None),
    ])
    r = Writer(c).update("zones", "z1", ZONE, version=2)
    assert r.confirmed and r.pending_index == 7 and r.version == 3
    assert fake.calls[0]["headers"]["If-Match"] == '"2"'
    assert "changeset" not in fake.calls[0]["query"]
    assert r.result() == {"apply": {"index": 7, "confirmed": True}}
    assert fake.done()


@pytest.mark.parametrize("apply_status", [status(8, actor="alice"), {"pending": None, "index": 8}])
def test_foreign_pending_index_is_never_confirmed(api, apply_status):
    c, fake, _clock = api([
        ("DELETE", "zones/z1", 204, PENDING, None),
        ("GET", "apply", 200, {}, apply_status),
    ])
    with pytest.raises(TestudoError) as e:
        Writer(c).delete("zones", "z1", version=2)
    assert e.value.code == "foreign_pending"
    assert "not confirming another actor's change" in e.value.describe()
    assert "2026-11-30T19:00:00Z" in e.value.describe()
    assert "POST apply/confirm" not in fake.paths()
    assert fake.done()


def test_423_is_retried_with_backoff(api):
    locked = {"error": "pending", "message": "a change is waiting", "pending": status(5, "alice")["pending"]}
    c, fake, clock = api([
        ("POST", "zones", 423, {}, locked),
        ("POST", "zones", 423, {}, locked),
        ("POST", "zones", 423, {}, locked),
        ("POST", "zones", 201, {"Testudo-Applied-Directly": "6"}, ZONE),
    ])
    r = Writer(c).create("zones", ZONE)
    assert r.applied_directly
    assert clock.sleeps == [1.0, 2.0, 4.0]
    assert fake.done()


def test_423_until_the_deadline_names_the_pending_actor(api):
    locked = {"error": "pending", "message": "a change is waiting", "pending": status(5, "alice")["pending"]}
    c, fake, clock = api([("POST", "zones", 423, {}, locked)] * 6, timeout=30)
    with pytest.raises(TestudoError) as e:
        Writer(c).create("zones", ZONE)
    assert e.value.status == 423
    assert "alice" in e.value.describe() and "gave up after 30s" in e.value.describe()
    assert clock.sleeps == [1.0, 2.0, 4.0, 8.0, 15.0]
    assert sum(clock.sleeps) <= 30
    assert fake.done()


def test_backoff_is_capped_at_15s(api):
    locked = {"error": "pending", "message": "x"}
    c, fake, clock = api([("POST", "zones", 423, {}, locked)] * 7 + [("POST", "zones", 201, {}, ZONE)], timeout=300)
    Writer(c).create("zones", ZONE)
    assert clock.sleeps == [1.0, 2.0, 4.0, 8.0, 15.0, 15.0, 15.0]


def test_502_stage_failed_reports_rollback(api):
    body = {"error": "stage_failed", "message": "nftables: apply failed", "stage": "nftables",
            "phase": "apply", "rolled_back": True}
    c, fake, _clock = api([("PUT", "zones/z1", 502, {}, body)])
    with pytest.raises(TestudoError) as e:
        Writer(c).update("zones", "z1", ZONE, version=2)
    assert e.value.status == 502 and e.value.rolled_back is True
    msg = e.value.describe()
    assert "stage nftables failed during apply" in msg and "was rolled back" in msg
    assert e.value.result()["rolled_back"] is True
    assert fake.paths() == ["PUT zones/z1"]  # nothing pending, nothing to confirm
    assert fake.done()


def test_confirm_failure_rolls_back_once(api):
    c, fake, _clock = api([
        ("POST", "zones", 201, PENDING, ZONE),
        ("GET", "apply", 200, {}, status(7)),
        ("POST", "apply/confirm", 403, {}, {"error": "forbidden", "message": "needs write permission"}),
        ("GET", "apply", 200, {}, status(7)),
        ("POST", "apply/rollback", 204, {}, None),
    ])
    with pytest.raises(TestudoError) as e:
        Writer(c).create("zones", ZONE)
    assert e.value.code == "confirm_failed" and e.value.rolled_back is True
    assert "needs write permission" in e.value.describe() and "was rolled back" in e.value.describe()
    assert fake.calls[-1]["body"]["reason"].startswith("dateo.testudo")
    assert fake.done()


def test_confirm_failure_does_not_roll_back_a_foreign_change(api):
    c, fake, _clock = api([
        ("POST", "zones", 201, PENDING, ZONE),
        ("GET", "apply", 200, {}, status(7)),
        ("POST", "apply/confirm", 409, {}, {"error": "nothing_pending", "message": "no change is waiting"}),
        ("GET", "apply", 200, {}, status(9, "alice")),
    ])
    with pytest.raises(TestudoError) as e:
        Writer(c).create("zones", ZONE)
    assert e.value.rolled_back is False
    assert "rolls it back by itself at 2026-11-30T19:00:00Z" in e.value.describe()
    assert "POST apply/rollback" not in fake.paths()
    assert fake.done()


def test_failed_rollback_is_reported_not_raised(api):
    c, fake, _clock = api([
        ("POST", "zones", 201, PENDING, ZONE),
        ("GET", "apply", 200, {}, status(7)),
        ("POST", "apply/confirm", None, {}, None),
        ("GET", "apply", 200, {}, status(7)),
        ("POST", "apply/rollback", None, {}, None),
    ])
    with pytest.raises(TestudoError) as e:
        Writer(c).create("zones", ZONE)
    assert e.value.code == "confirm_failed" and e.value.rolled_back is False
    assert fake.done()


def test_changeset_mode_records_without_confirming(api):
    c, fake, _clock = api([
        ("PUT", "zones/z1", 202, {"Testudo-Changeset": "cs1"}, {"changeset": "cs1", "changeset_version": 4, "ops": 2}),
    ])
    r = Writer(c, changeset="cs1").update("zones", "z1", ZONE, version=2)
    assert r.status == 202
    assert r.changeset == {"id": "cs1", "version": 4, "ops": 2}
    assert r.result() == {"changeset": {"id": "cs1", "version": 4, "ops": 2}}
    assert fake.calls[0]["query"] == {"changeset": "cs1"}
    assert fake.calls[0]["headers"]["If-Match"] == '"2"'
    assert fake.paths() == ["PUT zones/z1"]
    assert fake.done()


def test_validation_error_is_not_retried(api):
    body = {"error": "invalid", "message": "the zone is invalid",
            "fields": [{"field": "default_action", "rule": "enum", "message": "must be accept, drop or reject"}]}
    c, fake, _clock = api([("POST", "zones", 422, {}, body)])
    with pytest.raises(TestudoError) as e:
        Writer(c).create("zones", ZONE)
    assert e.value.status == 422
    assert "default_action: must be accept, drop or reject" in e.value.describe()
    assert fake.done()
