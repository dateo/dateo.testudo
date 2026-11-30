# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from ansible_collections.dateo.testudo.plugins.module_utils.object import (
    SECRET_MASK,
    ObjectSpec,
    compare,
    mask_secrets,
)

SPEC = ObjectSpec(
    read_only=["id", "created_at", "version"],
    secrets=["psk", "peers[].preshared_key"],
    maps=["labels"],
)
CURRENT = {
    "id": "t1", "created_at": "2026-11-30T10:00:00Z", "version": 4,
    "name": "wg0", "psk": SECRET_MASK, "labels": {"env": "prod"},
    "peers": [{"name": "a", "preshared_key": SECRET_MASK}],
    "options": {"mtu": 1420, "keepalive": 25},
}


def test_create_sends_everything_and_masks_the_diff():
    changed, payload, diff = compare({"name": "wg0", "psk": "s3cret", "description": None}, None, SPEC)
    assert changed
    assert payload == {"name": "wg0", "psk": "s3cret"}
    assert diff == {"before": {}, "after": {"name": "wg0", "psk": SECRET_MASK}}


def test_unchanged_ignores_read_only_and_secrets():
    desired = {"id": "other", "version": 1, "name": "wg0", "psk": "new-value",
               "labels": {"env": "prod"}, "peers": [{"name": "a", "preshared_key": "x"}]}
    changed, payload, _diff = compare(desired, CURRENT, SPEC)
    assert not changed
    # the mask goes back, so Testudo keeps the stored secret
    assert payload["psk"] == SECRET_MASK
    assert payload["peers"][0]["preshared_key"] == SECRET_MASK
    assert "id" not in payload and "created_at" not in payload


def test_update_secret_always_changes_and_sends_the_value():
    changed, payload, diff = compare({"name": "wg0", "psk": "new-value"}, CURRENT, SPEC, update_secret="always")
    assert changed
    assert payload["psk"] == "new-value"
    assert diff["after"]["psk"] == SECRET_MASK


def test_new_list_element_carries_its_secret():
    desired = {"peers": [{"name": "a", "preshared_key": "x"}, {"name": "b", "preshared_key": "y"}]}
    changed, payload, diff = compare(desired, CURRENT, SPEC)
    assert changed
    assert payload["peers"] == [{"name": "a", "preshared_key": SECRET_MASK}, {"name": "b", "preshared_key": "y"}]
    assert diff["after"]["peers"][1]["preshared_key"] == SECRET_MASK


def test_secret_set_where_the_server_has_none_is_a_change():
    current = dict(CURRENT, psk="")
    changed, payload, _diff = compare({"psk": "first"}, current, SPEC)
    assert changed and payload["psk"] == "first"


def test_maps_compare_whole():
    changed, payload, diff = compare({"labels": {}}, CURRENT, SPEC)
    assert changed and payload["labels"] == {}
    changed, payload, _diff = compare({"labels": {"env": "prod", "team": "net"}}, CURRENT, SPEC)
    assert changed and payload["labels"] == {"env": "prod", "team": "net"}


def test_nested_objects_compare_given_keys_only():
    changed, payload, _diff = compare({"options": {"mtu": 1420, "keepalive": None}}, CURRENT, SPEC)
    assert not changed
    changed, payload, diff = compare({"options": {"mtu": 1380}}, CURRENT, SPEC)
    assert changed
    assert payload["options"] == {"mtu": 1380, "keepalive": 25}
    assert diff["before"]["options"]["mtu"] == 1420 and diff["after"]["options"]["mtu"] == 1380


def test_missing_on_server_equals_zero_value():
    for value in ("", 0, False, [], {}):
        changed = compare({"description": value}, CURRENT, SPEC)[0]
        assert not changed, value
    changed = compare({"description": "set"}, CURRENT, SPEC)[0]
    assert changed


def test_bool_is_not_int():
    changed = compare({"enabled": True}, dict(CURRENT, enabled=1), SPEC)[0]
    assert changed


def test_list_order_and_length_matter():
    current = dict(CURRENT, ports=[80, 443])
    assert compare({"ports": [80, 443]}, current, SPEC)[0] is False
    assert compare({"ports": [443, 80]}, current, SPEC)[0] is True
    assert compare({"ports": [80]}, current, SPEC)[0] is True


def test_mask_secrets_leaves_empty_values():
    obj = {"psk": "", "peers": [{"preshared_key": "k"}, {"name": "x"}]}
    assert mask_secrets(obj, SPEC) == {"psk": "", "peers": [{"preshared_key": SECRET_MASK}, {"name": "x"}]}


def test_spec_path_parsing():
    assert ObjectSpec(secrets=["a[][].b", "m.*.k"]).secrets == (("a", "[]", "[]", "b"), ("m", "*", "k"))
