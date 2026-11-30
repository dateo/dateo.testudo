# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import pytest

from ansible_collections.dateo.testudo.plugins.modules import apply

CHANGE = {"type": "create", "kind": "filter_rule", "id": "r1", "name": "web-https", "after": {"name": "web-https"}}
CS = {"id": "cs1", "name": "web", "changes": [CHANGE]}
EMPTY = {"id": "cs1", "name": "web", "changes": []}
PENDING = {"index": 42, "actor": "ansible", "deadline": "2026-11-30T18:01:00Z", "note": "web"}
PENDING_HDR = {"Testudo-Pending": "42", "Testudo-Confirm-By": "2026-11-30T18:01:00Z"}


def status(pending):
    return {"pending": pending, "index": 42}


def test_apply_and_confirm(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"], "note": "web"}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "apply", 200, PENDING_HDR, {"pending": PENDING}),
        ("GET", "apply", 200, {}, status(PENDING)),
        ("POST", "apply/confirm", 204, {}, None),
    ])
    assert not failed and result["changed"]
    assert result["changes"] == [CHANGE]
    assert result["apply"] == {"index": 42, "confirmed": True}
    assert fake.calls[1]["body"] == {"changesets": ["cs1"], "note": "web"}
    assert "changeset" not in fake.calls[1]["query"]


def test_apply_without_confirm_returns_pending(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"], "confirm": False}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "apply", 200, PENDING_HDR, {"pending": PENDING}),
    ])
    assert not failed and result["changed"]
    assert result["pending"]["index"] == 42 and result["pending"]["deadline"] == "2026-11-30T18:01:00Z"
    assert result["apply"] == {"index": 42, "confirmed": False}
    assert "POST apply/confirm" not in fake.paths()


def test_applied_directly(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"]}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "apply", 200, {"Testudo-Applied-Directly": "42"}, {"pending": dict(PENDING, direct=True)}),
    ])
    assert result["apply"] == {"applied_directly": True} and "pending" not in result


def test_empty_change_set_is_unchanged_and_discarded(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1", "cs2"]}, [
        ("GET", "changesets/cs1", 200, {}, EMPTY),
        ("GET", "changesets/cs2", 200, {}, dict(EMPTY, id="cs2")),
        ("DELETE", "changesets/cs1", 204, {}, None),
        ("DELETE", "changesets/cs2", 404, {}, {"error": "not_found", "message": "gone"}),
    ])
    assert not failed and not result["changed"]
    assert result["discarded"] == ["cs1", "cs2"]
    assert "POST apply" not in fake.paths()


def test_empty_change_set_in_check_mode_is_kept(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"]}, [
        ("GET", "changesets/cs1", 200, {}, EMPTY),
    ], check=True)
    assert not result["changed"] and fake.paths() == ["GET changesets/cs1"]


def test_check_mode_shows_the_plan(run_module):
    plan = {"changes": [CHANGE], "rendered": {"nftables": "table inet testudo {}"}, "impact": {"confirm": True}}
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"]}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "plan", 200, {}, plan),
    ], check=True, diff=True)
    assert not failed and result["changed"]
    assert result["rendered"] == plan["rendered"] and result["impact"] == {"confirm": True}
    assert result["diff"][0]["after"] == {"name": "web-https"}
    assert "POST apply" not in fake.paths()


def test_change_set_with_a_problem_fails(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"]}, [
        ("GET", "changesets/cs1", 200, {}, dict(CS, problem="zone dmz was deleted")),
    ])
    assert failed and "zone dmz was deleted" in result["msg"]


def test_confirm_failure_rolls_back(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"]}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "apply", 200, PENDING_HDR, {"pending": PENDING}),
        ("GET", "apply", 200, {}, status(PENDING)),
        ("POST", "apply/confirm", 503, {}, {"error": "halted", "message": "halted"}),
        ("POST", "apply/confirm", 500, {}, {"error": "internal", "message": "internal error"}),
        ("GET", "apply", 200, {}, status(PENDING)),
        ("POST", "apply/rollback", 204, {}, None),
    ])
    assert failed and result["rolled_back"] is True and "was rolled back" in result["msg"]


def test_confirm_failure_without_rollback(run_module):
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"], "rollback_on_failure": False}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "apply", 200, PENDING_HDR, {"pending": PENDING}),
        ("GET", "apply", 200, {}, status(PENDING)),
        ("POST", "apply/confirm", 500, {}, {"error": "internal", "message": "internal error"}),
    ])
    assert failed and result["rolled_back"] is False
    assert "rolls it back by itself at 2026-11-30T18:01:00Z" in result["msg"]


def test_stage_failure(run_module):
    body = {"error": "stage_failed", "message": "suricata failed", "stage": "suricata", "phase": "apply", "rolled_back": True}
    result, failed, fake = run_module(apply.main, {"changesets": ["cs1"]}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("POST", "apply", 502, {}, body),
    ])
    assert failed and result["status"] == 502 and result["rolled_back"] is True


@pytest.mark.parametrize("action,path", [("confirm", "apply/confirm"), ("rollback", "apply/rollback")])
def test_settle_expected_index(run_module, action, path):
    result, failed, fake = run_module(apply.main, {"action": action, "expect_index": 42, "note": "ssh check failed"}, [
        ("GET", "apply", 200, {}, status(PENDING)),
        ("GET", "apply", 200, {}, status(PENDING)),
        ("POST", path, 204, {}, None),
    ])
    assert not failed and result["changed"] and result["pending"]["index"] == 42
    if action == "rollback":
        assert fake.calls[-1]["body"] == {"reason": "ssh check failed"}


@pytest.mark.parametrize("action", ["confirm", "rollback"])
def test_settle_refuses_another_index(run_module, action):
    other = dict(PENDING, index=43, actor="alice")
    result, failed, fake = run_module(apply.main, {"action": action, "expect_index": 42}, [
        ("GET", "apply", 200, {}, status(other)),
    ])
    assert failed and result["error"] == "foreign_pending" and "alice" in result["msg"]


def test_settle_expected_but_nothing_pending(run_module):
    result, failed, fake = run_module(apply.main, {"action": "confirm", "expect_index": 42}, [
        ("GET", "apply", 200, {}, status(None)),
    ])
    assert failed and result["error"] == "nothing_pending" and "change 42 is not pending" in result["msg"]


def test_settle_nothing_pending_without_expectation(run_module):
    result, failed, fake = run_module(apply.main, {"action": "confirm"}, [("GET", "apply", 200, {}, status(None))])
    assert not failed and not result["changed"]


def test_settle_in_check_mode(run_module):
    result, failed, fake = run_module(apply.main, {"action": "confirm", "expect_index": 42}, [
        ("GET", "apply", 200, {}, status(PENDING)),
    ], check=True)
    assert result["changed"] and fake.paths() == ["GET apply"]


@pytest.mark.parametrize("args,msg", [
    ({}, "changesets"),
    ({"action": "confirm", "changesets": ["cs1"]}, "changesets is only used with action=apply"),
    ({"changesets": ["cs1"], "expect_index": 1}, "expect_index is only used"),
])
def test_argument_errors(run_module, args, msg):
    result, failed, fake = run_module(apply.main, args, [])
    assert failed and msg in result["msg"]
