# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Write-only values (a user's password, a credential's value) and the personal fields Testudo may withhold."""

from __future__ import annotations

from ansible_collections.dateo.testudo.plugins.modules import user

U1 = "44444444-4444-4444-8444-444444444444"
ALICE = {"id": U1, "name": "alice", "username": "alice", "source": "local", "scope": "global",
         "email": "alice@example.org", "version": 2}
# As Testudo answers a token without view.personal on users.
ALICE_WITHHELD = {"id": U1, "name": "alice", "username": "", "source": "local", "scope": "global", "version": 2}
WITHHELD = {"ETag": '"2"', "Testudo-Withheld": "email,username"}
APPLIED = {"Testudo-Applied-Directly": "9", "ETag": '"3"'}
NEW = dict(name="alice", username="alice", source="local", password="correct horse battery")


def test_create_sets_the_password_after_the_object(run_module):
    result, failed, fake = run_module(user.main, NEW, [
        ("GET", "users", 200, {}, []),
        ("POST", "users", 201, APPLIED, dict(ALICE, version=3)),
        ("POST", "users/%s/password" % U1, 204, {}, None),
    ])
    assert not failed and result["changed"]
    assert "password" not in fake.calls[1]["body"]
    assert fake.calls[2]["body"] == {"password": "correct horse battery"}
    assert "correct horse battery" not in repr(result)


def test_create_in_check_mode_sets_nothing(run_module):
    result, failed, fake = run_module(user.main, NEW, [("GET", "users", 200, {}, [])], check=True)
    assert not failed and result["changed"]
    assert len(fake.calls) == 1


def test_password_is_not_sent_again_on_create(run_module):
    result, failed, fake = run_module(user.main, NEW, [
        ("GET", "users", 200, {}, [ALICE]),
        ("GET", "users/" + U1, 200, {"ETag": '"2"'}, ALICE),
    ])
    assert not failed and not result["changed"]


def test_password_with_update_secret_always(run_module):
    result, failed, fake = run_module(user.main, dict(NEW, update_secret="always"), [
        ("GET", "users", 200, {}, [ALICE]),
        ("GET", "users/" + U1, 200, {"ETag": '"2"'}, ALICE),
        ("POST", "users/%s/password" % U1, 204, {}, None),
    ])
    assert not failed and result["changed"]
    assert fake.calls[-1]["body"] == {"password": "correct horse battery"}


def test_password_with_update_secret_always_in_check_mode(run_module):
    result, failed, fake = run_module(user.main, dict(NEW, update_secret="always"), [
        ("GET", "users", 200, {}, [ALICE]),
        ("GET", "users/" + U1, 200, {"ETag": '"2"'}, ALICE),
    ], check=True)
    assert not failed and result["changed"]


def test_password_refused_by_testudo_after_the_create(run_module):
    problem = {"error": "invalid", "message": "the password needs at least 10 characters"}
    result, failed, fake = run_module(user.main, dict(NEW, password="short"), [
        ("GET", "users", 200, {}, []),
        ("POST", "users", 201, APPLIED, dict(ALICE, version=3)),
        ("POST", "users/%s/password" % U1, 422, {}, problem),
    ])
    assert failed and result["status"] == 422
    assert result["msg"].startswith("the user was created, but setting password failed: ")
    assert "at least 10 characters" in result["msg"]


def test_password_cannot_go_into_a_change_set(run_module):
    result, failed, fake = run_module(user.main, dict(NEW, changeset="cs1"), [])
    assert failed and "change set" in result["msg"]


def test_withheld_fields_cannot_be_compared(run_module):
    result, failed, fake = run_module(user.main, {"name": "alice", "email": "alice@example.org"}, [
        ("GET", "users", 200, {}, [ALICE_WITHHELD]),
        ("GET", "users/" + U1, 200, WITHHELD, ALICE_WITHHELD),
    ])
    assert failed and result["error"] == "withheld"
    assert "email, username" in result["msg"] and "cannot compare email" in result["msg"]


def test_withheld_fields_would_be_cleared_by_an_update(run_module):
    result, failed, fake = run_module(user.main, {"name": "alice", "disabled": True}, [
        ("GET", "users", 200, {}, [ALICE_WITHHELD]),
        ("GET", "users/" + U1, 200, WITHHELD, ALICE_WITHHELD),
    ])
    assert failed and result["error"] == "withheld"
    assert "an update would clear them" in result["msg"]
    assert [c["method"] for c in fake.calls] == ["GET", "GET"]


def test_withheld_fields_do_not_matter_when_nothing_changes(run_module):
    result, failed, fake = run_module(user.main, {"name": "alice", "source": "local"}, [
        ("GET", "users", 200, {}, [ALICE_WITHHELD]),
        ("GET", "users/" + U1, 200, WITHHELD, ALICE_WITHHELD),
    ])
    assert not failed and not result["changed"]


def test_withheld_fields_do_not_stop_a_removal(run_module):
    result, failed, fake = run_module(user.main, {"name": "alice", "state": "absent"}, [
        ("GET", "users", 200, {}, [ALICE_WITHHELD]),
        ("GET", "users/" + U1, 200, WITHHELD, ALICE_WITHHELD),
        ("DELETE", "users/" + U1, 204, {"Testudo-Applied-Directly": "9"}, None),
    ])
    assert not failed and result["changed"]


def test_credential_value_is_put_after_the_create(run_module):
    from ansible_collections.dateo.testudo.plugins.modules import credential

    c1 = "55555555-5555-4555-8555-555555555555"
    cred = {"id": c1, "name": "psk", "type": "psk", "scope": "global", "version": 1}
    result, failed, fake = run_module(credential.main, {"name": "psk", "type": "psk", "value": "s3cret-psk-value"}, [
        ("GET", "credentials", 200, {}, []),
        ("POST", "credentials", 201, APPLIED, cred),
        ("PUT", "credentials/%s/value" % c1, 200, {}, dict(cred, value_set=True)),
    ])
    assert not failed and result["changed"]
    assert "value" not in fake.calls[1]["body"]
    assert fake.calls[2]["body"] == {"value": "s3cret-psk-value"}
    assert "s3cret-psk-value" not in repr(result)
