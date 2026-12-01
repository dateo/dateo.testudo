# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The runtime of generated modules (module_utils/kind.py), through zone, alias and filter_rule."""

from __future__ import annotations

from ansible_collections.dateo.testudo.plugins.modules import alias, filter_rule, filter_rule_info, route, zone, zone_info

Z1 = "11111111-1111-4111-8111-111111111111"
Z2 = "22222222-2222-4222-8222-222222222222"
R1 = "33333333-3333-4333-8333-333333333333"
DMZ = {"id": Z1, "name": "dmz", "scope": "global", "default_action": "drop", "version": 3,
       "created_at": "2026-11-30T10:00:00Z"}
WAN = {"id": Z2, "name": "wan", "scope": "global", "default_action": "drop", "version": 1}
APPLIED = {"Testudo-Applied-Directly": "9", "ETag": '"4"'}


def test_unchanged_object_sends_nothing(run_module):
    result, failed, fake = run_module(zone.main, {"name": "dmz", "default_action": "drop"}, [
        ("GET", "zones", 200, {}, [DMZ, WAN]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, DMZ),
    ])
    assert not failed and not result["changed"]
    assert result["object"]["id"] == Z1


def test_update_sends_the_merged_object_with_if_match(run_module):
    updated = dict(DMZ, default_action="reject", version=4)
    result, failed, fake = run_module(zone.main, {"name": "dmz", "default_action": "reject"}, [
        ("GET", "zones", 200, {}, [DMZ]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, DMZ),
        ("PUT", "zones/" + Z1, 200, APPLIED, updated),
    ], diff=True)
    assert not failed and result["changed"]
    put = fake.calls[-1]
    assert put["headers"]["If-Match"] == '"3"'
    assert put["body"] == {"name": "dmz", "scope": "global", "default_action": "reject"}  # no read-only fields
    assert result["diff"]["before"]["default_action"] == "drop" and result["diff"]["after"]["default_action"] == "reject"
    assert result["object"] == updated and result["apply"] == {"applied_directly": True}


def test_create_needs_the_required_fields(run_module):
    result, failed, fake = run_module(zone.main, {"name": "lab"}, [("GET", "zones", 200, {}, [DMZ])])
    assert failed and "also give: default_action" in result["msg"]


def test_create_defaults_scope_and_picks_an_id(run_module):
    result, failed, fake = run_module(zone.main, {"name": "lab", "default_action": "drop"}, [
        ("GET", "zones", 200, {}, [DMZ]),
        ("POST", "zones", 201, APPLIED, {"id": "from-server", "name": "lab"}),
    ])
    body = fake.calls[-1]["body"]
    assert body["scope"] == "global" and len(body["id"]) == 36
    assert result["changed"] and result["object"]["id"] == "from-server"


def test_create_in_check_mode(run_module):
    result, failed, fake = run_module(zone.main, {"name": "lab", "default_action": "drop", "id": Z2}, [
        ("GET", "zones/" + Z2, 404, {}, {"error": "not_found", "message": "no such zone"}),
    ], check=True)
    assert result["changed"] and result["object"]["id"] == Z2
    assert fake.paths() == ["GET zones/" + Z2]


def test_ambiguous_name_fails(run_module):
    other = dict(DMZ, id=Z2, scope="site:44444444-4444-4444-8444-444444444444")
    result, failed, fake = run_module(zone.main, {"name": "dmz", "default_action": "drop"}, [
        ("GET", "zones", 200, {}, [DMZ, other]),
    ])
    assert failed and result["error"] == "ambiguous_name" and "give scope or id" in result["msg"]


def test_scope_narrows_the_name(run_module):
    other = dict(DMZ, id=Z2, scope="site:44444444-4444-4444-8444-444444444444")
    result, failed, fake = run_module(zone.main, {"name": "dmz", "scope": "global", "default_action": "drop"}, [
        ("GET", "zones", 200, {}, [DMZ, other]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, DMZ),
    ])
    assert not failed and not result["changed"]


def test_references_by_name_are_resolved(run_module):
    rule = {"id": R1, "name": "web", "scope": "global", "action": "accept", "protocol": "tcp",
            "from_zones": [Z2], "to_zones": [Z1, "this-firewall"]}
    result, failed, fake = run_module(filter_rule.main, {
        "name": "web", "action": "accept", "protocol": "tcp",
        "from_zones": ["wan"], "to_zones": ["dmz", "this-firewall"],
    }, [
        ("GET", "filter-rules", 200, {}, [rule]),
        ("GET", "filter-rules/" + R1, 200, {"ETag": '"2"'}, rule),
        ("GET", "zones", 200, {}, [DMZ, WAN]),
    ])
    assert not failed and not result["changed"]  # names resolved to the IDs already stored


def test_unknown_reference_fails(run_module):
    result, failed, fake = run_module(filter_rule.main, {
        "name": "web", "action": "accept", "protocol": "tcp", "to_zones": ["nowhere"],
    }, [
        ("GET", "filter-rules", 200, {}, []),
        ("GET", "zones", 200, {}, [DMZ]),
    ])
    assert failed and result["error"] == "unknown_reference" and "no zone is named 'nowhere'" in result["msg"]


def test_reference_across_kinds_is_ambiguous(run_module):
    result, failed, fake = run_module(filter_rule.main, {
        "name": "web", "action": "accept", "protocol": "tcp", "services": [{"ref": "web"}],
    }, [
        ("GET", "filter-rules", 200, {}, []),
        ("GET", "services", 200, {}, [{"id": Z1, "name": "web"}]),
        ("GET", "service-groups", 200, {}, [{"id": Z2, "name": "web"}]),
        ("GET", "aliases", 200, {}, []),
    ])
    assert failed and result["error"] == "ambiguous_reference"


def test_changeset_mode_records_and_returns_the_payload(run_module):
    result, failed, fake = run_module(zone.main, {"name": "lab", "default_action": "drop", "changeset": "cs1"}, [
        ("GET", "zones", 200, {}, []),
        ("POST", "zones", 202, {}, {"changeset": "cs1", "changeset_version": 2, "ops": 1}),
    ])
    assert result["changed"] and fake.calls[-1]["query"] == {"changeset": "cs1"}
    assert result["object"]["name"] == "lab" and result["object"]["id"] == fake.calls[-1]["body"]["id"]
    assert result["changeset"] == {"id": "cs1", "version": 2, "ops": 1}


def test_absent(run_module):
    result, failed, fake = run_module(zone.main, {"name": "dmz", "state": "absent"}, [
        ("GET", "zones", 200, {}, [DMZ]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, DMZ),
        ("DELETE", "zones/" + Z1, 204, {"Testudo-Applied-Directly": "10"}, None),
    ])
    assert result["changed"] and fake.calls[-1]["headers"]["If-Match"] == '"3"'


def test_absent_when_missing(run_module):
    result, failed, fake = run_module(zone.main, {"name": "lab", "state": "absent"}, [("GET", "zones", 200, {}, [DMZ])])
    assert not failed and not result["changed"]


def test_in_use_is_explained(run_module):
    body = {"error": "in_use", "message": "zone dmz is referenced",
            "used_by": [{"kind": "filter_rule", "id": R1, "name": "web", "field": "to_zones"}]}
    result, failed, fake = run_module(zone.main, {"name": "dmz", "state": "absent"}, [
        ("GET", "zones", 200, {}, [DMZ]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, DMZ),
        ("DELETE", "zones/" + Z1, 409, {}, body),
    ])
    assert failed and "still referenced by filter_rule web" in result["msg"]


def test_required_if_from_the_schema(run_module):
    result, failed, fake = run_module(alias.main, {"name": "block", "type": "url_table"}, [])
    assert failed and "url" in result["msg"]


def test_id_or_name_is_needed(run_module):
    result, failed, fake = run_module(zone.main, {"default_action": "drop"}, [])
    assert failed and "give id or name" in result["msg"]


def test_info_lists_with_query(run_module):
    result, failed, fake = run_module(zone_info.main, {"q": "dmz", "sort": "-name", "limit": 5}, [
        ("GET", "zones", 200, {}, [DMZ]),
    ])
    assert not failed and result["objects"] == [DMZ]
    assert fake.calls[0]["query"] == {"q": "dmz", "sort": "-name", "limit": "5"}


def test_info_by_name_and_id(run_module):
    result, failed, fake = run_module(zone_info.main, {"name": "wan"}, [("GET", "zones", 200, {}, [DMZ, WAN])])
    assert result["objects"] == [WAN]
    result, failed, fake = run_module(filter_rule_info.main, {"id": R1}, [
        ("GET", "filter-rules/" + R1, 404, {}, {"error": "not_found", "message": "x"}),
    ])
    assert result["objects"] == []


def test_match_terms_compare_with_what_the_server_answers(run_module):
    """from_addresses/services are Testudo Match terms: {ref, literal, negate}."""
    stored = {"id": R1, "name": "web", "scope": "global", "action": "accept", "protocol": "tcp", "enabled": True,
              "sequence": 0, "from_addresses": [{"ref": Z1}], "to_addresses": [{"literal": "10.0.0.0/24", "negate": True}]}
    result, failed, fake = run_module(filter_rule.main, {
        "name": "web", "action": "accept", "protocol": "tcp",
        "from_addresses": [{"ref": "dmz"}], "to_addresses": [{"literal": "10.0.0.0/24", "negate": True}],
    }, [
        ("GET", "filter-rules", 200, {}, [stored]),
        ("GET", "filter-rules/" + R1, 200, {"ETag": '"2"'}, stored),
        ("GET", "aliases", 200, {}, [{"id": Z1, "name": "dmz"}]),
        ("GET", "hosts", 200, {}, []),
        ("GET", "host-groups", 200, {}, []),
    ])
    assert not failed and not result["changed"]
    assert result["object"]["from_addresses"] == [{"ref": Z1}]


def test_match_terms_are_sent_as_terms(run_module):
    stored = {"id": R1, "name": "web", "scope": "global", "action": "accept", "protocol": "tcp",
              "from_addresses": [{"ref": Z1}]}
    result, failed, fake = run_module(filter_rule.main, {
        "name": "web", "from_addresses": [{"ref": Z1}, {"literal": "192.0.2.0/24", "negate": True}],
    }, [
        ("GET", "filter-rules", 200, {}, [stored]),
        ("GET", "filter-rules/" + R1, 200, {"ETag": '"2"'}, stored),
        ("PUT", "filter-rules/" + R1, 200, APPLIED, stored),
    ])
    assert result["changed"]
    assert fake.calls[-1]["body"]["from_addresses"] == [{"ref": Z1}, {"literal": "192.0.2.0/24", "negate": True}]


def test_a_match_term_needs_ref_or_literal(run_module):
    result, failed, fake = run_module(filter_rule.main, {"name": "web", "services": [{"negate": True}]}, [])
    assert failed and "literal" in result["msg"] and "ref" in result["msg"]


ROUTE = {"id": R1, "name": "branch", "scope": "global", "destination": "10.20.0.0/16", "gateway": Z1, "version": 2}


def test_giving_one_side_of_an_exclusion_clears_the_other(run_module):
    """route: gateway and gateway_group exclude each other (x-excluded-with)."""
    result, failed, fake = run_module(route.main, {"name": "branch", "gateway_group": "uplinks"}, [
        ("GET", "routes", 200, {}, [ROUTE]),
        ("GET", "routes/" + R1, 200, {"ETag": '"2"'}, ROUTE),
        ("PUT", "routes/" + R1, 200, APPLIED, {"id": R1, "name": "branch", "gateway_group": "uplinks"}),
    ], diff=True)
    assert not failed and result["changed"]
    body = fake.calls[-1]["body"]
    assert body["gateway_group"] == "uplinks" and body["gateway"] == ""
    assert result["diff"]["after"]["gateway"] == ""


def test_the_cleared_side_missing_on_the_server_is_no_change(run_module):
    stored = {"id": R1, "name": "branch", "scope": "global", "destination": "10.20.0.0/16", "gateway_group": "uplinks"}
    result, failed, fake = run_module(route.main, {"name": "branch", "gateway_group": "uplinks"}, [
        ("GET", "routes", 200, {}, [stored]),
        ("GET", "routes/" + R1, 200, {"ETag": '"3"'}, stored),
    ])
    assert not failed and not result["changed"]


def test_both_sides_of_an_exclusion_are_refused(run_module):
    result, failed, fake = run_module(route.main, {"name": "branch", "gateway": Z1, "gateway_group": "uplinks"}, [])
    assert failed and "mutually exclusive" in result["msg"]


T1 = "44444444-4444-4444-8444-444444444444"
TUNNEL_ARGS = {"name": "vpn", "device": "wg0", "mode": "road_warrior", "listen_port": 51820,
               "addresses": ["10.66.0.1/24"], "zone": Z1, "client_endpoint": "vpn.example.net:51820",
               "scope": "node:" + Z2}


def test_wg_tunnel_gets_its_key_pair_from_testudo(run_module):
    from ansible_collections.dateo.testudo.plugins.modules import wg_tunnel
    made = {"key_ref": "wg-key-1", "public_key": "PUB="}
    answer = {"id": T1, "name": "vpn", "public_key": "PUB=", "key_ref": "********", "endpoint": "vpn.example.net:51820"}
    result, failed, fake = run_module(wg_tunnel.main, TUNNEL_ARGS, [
        ("GET", "wg-tunnels", 200, {}, []),
        ("POST", "wg/tunnel-key", 201, {}, made),
        ("POST", "wg-tunnels", 201, APPLIED, answer),
    ])
    assert not failed and result["changed"]
    body = fake.calls[-1]["body"]
    assert body["key_ref"] == "wg-key-1" and body["public_key"] == "PUB="
    assert body["endpoint"] == "vpn.example.net:51820" and "client_endpoint" not in body
    assert result["object"]["public_key"] == "PUB=" and result["object"]["key_ref"] == "********"


def test_wg_tunnel_in_check_mode_asks_for_no_key(run_module):
    from ansible_collections.dateo.testudo.plugins.modules import wg_tunnel
    result, failed, fake = run_module(wg_tunnel.main, TUNNEL_ARGS, [("GET", "wg-tunnels", 200, {}, [])], check=True)
    assert result["changed"] and fake.paths() == ["GET wg-tunnels"]


def test_an_update_sends_the_masked_key_back(run_module):
    """Testudo keeps a stored secret only where it gets the mask back."""
    from ansible_collections.dateo.testudo.plugins.modules import wg_tunnel
    stored = dict(TUNNEL_ARGS, id=T1, scope="global", key_ref="********", public_key="PUB=", version=3,
                  endpoint="vpn.example.net:51820")
    del stored["client_endpoint"]
    result, failed, fake = run_module(wg_tunnel.main, {"name": "vpn", "mtu": 1380}, [
        ("GET", "wg-tunnels", 200, {}, [stored]),
        ("GET", "wg-tunnels/" + T1, 200, {"ETag": '"3"'}, stored),
        ("PUT", "wg-tunnels/" + T1, 200, APPLIED, dict(stored, mtu=1380)),
    ])
    body = fake.calls[-1]["body"]
    assert body["key_ref"] == "********" and body["public_key"] == "PUB=" and body["mtu"] == 1380
    assert "wg/tunnel-key" not in " ".join(fake.paths())


def test_renamed_option_reaches_the_field(run_module):
    from ansible_collections.dateo.testudo.plugins.modules import wg_peer
    stored = {"id": R1, "name": "laptop", "scope": "global", "tunnel": T1, "public_key": "P=",
              "allowed_ips": ["10.66.0.10/32"], "endpoint": "198.51.100.9:51820"}
    result, failed, fake = run_module(wg_peer.main, {"name": "laptop", "peer_endpoint": "198.51.100.9:51820"}, [
        ("GET", "wg-peers", 200, {}, [stored]),
        ("GET", "wg-peers/" + R1, 200, {"ETag": '"1"'}, stored),
    ])
    assert not failed and not result["changed"]


def test_a_node_scoped_kind_needs_a_scope_to_be_created(run_module):
    """bond allows node scope only (x-scopes), so there is no global default."""
    from ansible_collections.dateo.testudo.plugins.modules import bond
    result, failed, fake = run_module(bond.main, {"name": "uplink", "device": "bond0", "mode": "active-backup",
                                                  "members": [Z1]}, [("GET", "bonds", 200, {}, [])])
    assert failed and "also give: scope" in result["msg"]
    assert fake.paths() == ["GET bonds"]


def test_a_node_scoped_kind_is_created_with_the_given_scope(run_module):
    from ansible_collections.dateo.testudo.plugins.modules import bond
    scope = "node:" + Z2
    result, failed, fake = run_module(bond.main, {"name": "uplink", "device": "bond0", "mode": "active-backup",
                                                  "members": [Z1], "scope": scope}, [
        ("GET", "bonds", 200, {}, []),
        ("POST", "bonds", 201, APPLIED, {"id": R1, "name": "uplink", "scope": scope}),
    ])
    assert not failed and fake.calls[-1]["body"]["scope"] == scope


def test_numbers_and_booleans_in_string_maps_become_strings(run_module):
    current = dict(DMZ, labels={"tier": "1", "prod": "true"})
    result, failed, fake = run_module(zone.main, {"name": "dmz", "labels": {"tier": 1, "prod": True}}, [
        ("GET", "zones", 200, {}, [current]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, current),
    ])
    assert not failed and not result["changed"]  # 1 and True are what Testudo stored as "1" and "true"

    result, failed, fake = run_module(zone.main, {"name": "dmz", "labels": {"tier": 2}}, [
        ("GET", "zones", 200, {}, [current]),
        ("GET", "zones/" + Z1, 200, {"ETag": '"3"'}, current),
        ("PUT", "zones/" + Z1, 200, APPLIED, dict(current, labels={"tier": "2"})),
    ])
    assert not failed and result["changed"]
    assert fake.calls[-1]["body"]["labels"] == {"tier": "2"}
