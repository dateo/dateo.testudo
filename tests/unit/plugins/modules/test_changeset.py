# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from ansible_collections.dateo.testudo.plugins.modules import changeset

CS = {"id": "cs1", "name": "web", "owner": "ansible", "version": 1, "updated_at": "2026-11-30T18:00:00Z", "ops": None,
      "changes": []}
CHANGE = {"type": "create", "kind": "zone", "id": "z1", "name": "dmz", "after": {"name": "dmz"}}


def test_open(run_module):
    result, failed, fake = run_module(changeset.main, {"name": "web"}, [("POST", "changesets", 201, {}, CS)])
    assert not failed and result["changed"] and result["id"] == "cs1"
    assert "ops" not in result["changeset"]
    assert fake.calls[0]["body"] == {"name": "web"}


def test_open_in_check_mode_writes_nothing(run_module):
    result, failed, fake = run_module(changeset.main, {"name": "web"}, [], check=True)
    assert result == {"changed": True}


def test_read_with_diff(run_module):
    cs = dict(CS, changes=[CHANGE])
    result, failed, fake = run_module(changeset.main, {"id": "cs1"}, [("GET", "changesets/cs1", 200, {}, cs)], diff=True)
    assert not failed and not result["changed"]
    assert result["changeset"]["changes"] == [CHANGE]
    assert result["diff"] == [{"before_header": "create zone dmz", "after_header": "create zone dmz",
                               "before": {}, "after": {"name": "dmz"}}]


def test_read_missing_fails(run_module):
    result, failed, fake = run_module(changeset.main, {"id": "nope"},
                                      [("GET", "changesets/nope", 404, {}, {"error": "not_found", "message": "no such change set"})])
    assert failed and result["status"] == 404 and "no such change set" in result["msg"]


def test_discard(run_module):
    result, failed, fake = run_module(changeset.main, {"id": "cs1", "state": "absent"}, [
        ("GET", "changesets/cs1", 200, {}, CS),
        ("DELETE", "changesets/cs1", 204, {}, None),
    ])
    assert not failed and result["changed"]


def test_discard_missing_is_unchanged(run_module):
    result, failed, fake = run_module(changeset.main, {"id": "cs1", "state": "absent"},
                                      [("GET", "changesets/cs1", 404, {}, {"error": "not_found", "message": "x"})])
    assert not failed and not result["changed"]


def test_discard_in_check_mode(run_module):
    result, failed, fake = run_module(changeset.main, {"id": "cs1", "state": "absent"},
                                      [("GET", "changesets/cs1", 200, {}, CS)], check=True)
    assert result["changed"] and fake.paths() == ["GET changesets/cs1"]


def test_name_or_id_is_required(run_module):
    result, failed, fake = run_module(changeset.main, {}, [])
    assert failed and "one of the following is required: name, id" in result["msg"]
