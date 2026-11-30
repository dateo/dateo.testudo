# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import pytest

from ansible_collections.dateo.testudo.plugins.module_utils.client import (
    TestudoClient,
    TestudoError,
    connection_argument_spec,
    parse_etag,
)


def test_endpoint_gets_api_path():
    assert TestudoClient("https://t:8443", "x").base == "https://t:8443/api/v1"
    assert TestudoClient("https://t:8443/api/v1/", "x").base == "https://t:8443/api/v1"
    assert TestudoClient("https://t:8443/", "x").url("zones/a b", {"changeset": "c", "x": None}) == \
        "https://t:8443/api/v1/zones/a b?changeset=c"


@pytest.mark.parametrize("value,version", [('"12"', 12), ('W/"3"', 3), (None, None), ('"x"', None)])
def test_parse_etag(value, version):
    assert parse_etag(value) == version


def test_request_sends_token_and_options(api):
    c, fake, _clock = api([("GET", "whoami", 200, {}, {"name": "ansible"})])
    assert c.request("GET", "whoami").body == {"name": "ansible"}
    call = fake.calls[0]
    assert call["headers"]["Authorization"] == "Bearer tok"
    assert call["kwargs"]["validate_certs"] is True
    assert call["kwargs"]["timeout"] == 60
    assert call["kwargs"]["follow_redirects"] == "none"


def test_get_returns_object_and_version(api):
    c, fake, _clock = api([("GET", "zones/z1", 200, {"ETag": '"5"'}, {"id": "z1"})])
    assert c.get("zones", "z1") == ({"id": "z1"}, 5)


def test_get_missing_is_none(api):
    c, fake, _clock = api([("GET", "zones/z1", 404, {}, {"error": "not_found", "message": "no such zone"})])
    assert c.get("zones", "z1") == (None, None)


def test_find_by_name(api):
    c, fake, _clock = api([
        ("GET", "zones", 200, {}, [{"id": "z1", "name": "lan"}, {"id": "z2", "name": "dmz"}]),
        ("GET", "zones/z2", 200, {"ETag": '"1"'}, {"id": "z2", "name": "dmz"}),
    ])
    assert c.find("zones", "dmz") == ({"id": "z2", "name": "dmz"}, 1)


def test_503_is_retried(api):
    c, fake, clock = api([
        ("POST", "zones", 503, {}, {"error": "not_leader", "message": "not the leader"}),
        ("POST", "zones", 503, {}, {"error": "no_quorum", "message": "no quorum"}),
        ("POST", "zones", 201, {}, {"id": "z1"}),
    ])
    assert c.request("POST", "zones", body={}).status == 201
    assert clock.sleeps == [1.0, 2.0]
    assert fake.done()


def test_503_until_the_deadline(api):
    c, fake, clock = api([("GET", "zones", 503, {}, {"error": "halted", "message": "halted"})] * 4, timeout=10)
    with pytest.raises(TestudoError) as e:
        c.request("GET", "zones")
    assert e.value.code == "halted"
    assert clock.sleeps == [1.0, 2.0, 4.0]


def test_connection_error_is_retried_for_get_only(api):
    c, fake, clock = api([("GET", "zones", None, {}, None), ("GET", "zones", 200, {}, [])])
    assert c.request("GET", "zones").body == []
    assert clock.sleeps == [1.0]
    assert fake.done()

    c, fake, clock = api([("POST", "zones", None, {}, None)])
    with pytest.raises(TestudoError) as e:
        c.request("POST", "zones", body={})
    assert e.value.status is None and "cannot reach Testudo" in e.value.describe()
    assert clock.sleeps == []


def test_problem_decoding(api):
    body = {"error": "inconsistent", "message": "the model is inconsistent",
            "problems": [{"kind": "filter_rule", "name": "web", "field": "to", "message": "zone dmz does not exist"}]}
    c, fake, _clock = api([("POST", "filter_rules", 422, {}, body)])
    with pytest.raises(TestudoError) as e:
        c.request("POST", "filter_rules", body={})
    err = e.value
    assert (err.status, err.code) == (422, "inconsistent")
    assert "filter_rule web to: zone dmz does not exist" in err.describe()
    assert err.result()["problems"] == body["problems"]


def test_conflict_names_changed_fields(api):
    body = {"error": "conflict", "message": "version mismatch", "current_version": 9,
            "diff": [{"field": "name", "yours": "a", "current": "b"}]}
    c, fake, _clock = api([("PUT", "zones/z1", 409, {}, body)])
    with pytest.raises(TestudoError) as e:
        c.request("PUT", "zones/z1", body={})
    assert "now version 9, fields: name" in e.value.describe()


def test_non_json_error_body(api):
    c, fake, _clock = api([("GET", "zones", 500, {}, b"<html>boom</html>")])
    with pytest.raises(TestudoError) as e:
        c.request("GET", "zones")
    assert e.value.status == 500 and "boom" in e.value.describe()


def test_argument_spec_matches_doc_fragment():
    spec = connection_argument_spec()
    assert set(spec) == {"endpoint", "token", "validate_certs", "ca_path", "timeout"}
    assert spec["token"]["no_log"] is True
    assert spec["endpoint"]["fallback"][1] == ["TESTUDO_ENDPOINT"]


def test_field_errors_already_in_the_message_are_not_repeated(api):
    body = {"error": "invalid", "message": "alias invalid: entries[1]: notaname is not valid",
            "fields": [{"field": "entries[1]", "rule": "alias_fqdn", "message": "notaname is not valid"}]}
    c, fake, _clock = api([("POST", "aliases", 422, {}, body)])
    with pytest.raises(TestudoError) as e:
        c.request("POST", "aliases", body={})
    assert e.value.describe() == "alias invalid: entries[1]: notaname is not valid"


def test_used_by_already_in_the_message_is_not_repeated(api):
    body = {"error": "in_use", "message": 'zone "dmz" is still used by: filter_rule "web" (to_zones[0])',
            "used_by": [{"kind": "filter_rule", "id": "r1", "name": "web", "field": "to_zones[0]"}]}
    c, fake, _clock = api([("DELETE", "zones/z1", 409, {}, body)])
    with pytest.raises(TestudoError) as e:
        c.request("DELETE", "zones/z1")
    assert e.value.describe() == body["message"]
