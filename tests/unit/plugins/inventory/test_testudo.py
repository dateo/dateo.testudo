# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The dateo.testudo.testudo inventory plugin, against a scripted API."""

from __future__ import annotations

import pytest

from ansible.errors import AnsibleParserError
from ansible.inventory.data import InventoryData
from ansible.parsing.dataloader import DataLoader

from ansible_collections.dateo.testudo.plugins.inventory.testudo import InventoryModule
from ansible_collections.dateo.testudo.plugins.module_utils import client as client_mod

from ..module_utils.fake_api import BASE, FakeAPI

try:  # ansible-core 2.19 and later: expressions from the inventory file are trusted when it is read
    from ansible.template import trust_as_template
except ImportError:
    def trust_as_template(value):
        return value

SITE = "11111111-1111-4111-8111-111111111111"
NODE = "22222222-2222-4222-8222-222222222222"
DMZ = "33333333-3333-4333-8333-333333333333"
WEB1 = "44444444-4444-4444-8444-444444444444"
WEB2 = "55555555-5555-4555-8555-555555555555"
DB = "66666666-6666-4666-8666-666666666666"
DUP = "77777777-7777-4777-8777-777777777777"
WEBGROUP = "88888888-8888-4888-8888-888888888888"
ALLGROUP = "99999999-9999-4999-8999-999999999999"
SW1 = "dev-sw1"

HOSTS = [
    {"id": WEB1, "name": "web1", "scope": "site:" + SITE, "addresses": ["198.51.100.10"], "tags": ["web"],
     "labels": {"env": "prod"}, "devices": []},
    {"id": WEB2, "name": "web2", "scope": "global", "addresses": ["198.51.100.11/32"], "fqdns": ["web2.example.org"]},
    {"id": DB, "name": "db", "scope": "node:" + NODE, "addresses": ["10.0.5.0/24"], "fqdns": ["db.example.org"],
     "devices": [SW1]},
    {"id": DUP, "name": "web1", "scope": "global", "addresses": ["203.0.113.5"]},
]
HOST_GROUPS = [
    {"id": WEBGROUP, "name": "webservers", "members": [WEB1, "198.51.100.0/28"]},
    {"id": ALLGROUP, "name": "all-servers", "members": [WEBGROUP, DB]},
]
INTERFACES = [{"id": "if1", "name": "dmz", "zone": DMZ, "addresses": ["198.51.100.1/24", "2001:db8::1/64"]},
              {"id": "if2", "name": "lan", "addresses": ["10.0.5.1/24"]}]
ZONES = [{"id": DMZ, "name": "dmz"}]
SITES = [{"id": SITE, "name": "hq", "networks": ["198.51.100.0/24"]}]
NODES = [{"id": NODE, "name": "fw1", "site": SITE}]
INFRA = {"map": {"devices": [
    {"id": SW1, "name": "sw1", "address": "10.0.5.2", "polled": True, "class": "switch", "model": "C9300"},
    {"id": "dev-ap1", "name": "ap1", "address": "198.51.100.40", "polled": True, "class": "access-point"},
    {"id": "dev-n", "name": "neighbour", "polled": False, "class": "router"},
], "links": [], "hosts": []}, "running": False}


def steps(hosts=None, infra=(200, INFRA), host_groups=(200, HOST_GROUPS), sources=("hosts", "devices")):
    hosts = HOSTS if hosts is None else hosts
    out = []
    if "hosts" in sources:
        out.append(("GET", "hosts", 200, {}, hosts))
    if "devices" in sources:
        out.append(("GET", "infra", infra[0], {}, infra[1]))
    out += [("GET", "host-groups", host_groups[0], {}, host_groups[1]), ("GET", "interfaces", 200, {}, INTERFACES),
            ("GET", "zones", 200, {}, ZONES), ("GET", "sites", 200, {}, SITES), ("GET", "cluster-nodes", 200, {}, NODES)]
    return out


@pytest.fixture
def run(monkeypatch, tmp_path):
    def run(script, **options):
        fake = FakeAPI(script)
        monkeypatch.setattr(client_mod, "open_url", fake)
        plugin = InventoryModule()
        opts = dict(plugin="dateo.testudo.testudo", endpoint=BASE, token="tok", validate_certs=True, ca_path=None,
                    timeout=10, sources=["hosts", "devices"], neighbours=False, compose={}, groups={},
                    keyed_groups=[], strict=False, leading_separator=True, use_extra_vars=False, cache=False,
                    cache_plugin="memory", cache_timeout=3600, cache_connection=None, cache_prefix="testudo")
        opts.update(options)
        plugin._options = opts
        monkeypatch.setattr(plugin, "_read_config_data", lambda path: None)
        warnings = []
        monkeypatch.setattr(plugin.display, "warning", warnings.append)
        inventory = InventoryData()
        plugin.parse(inventory, DataLoader(), str(tmp_path / "x.testudo.yml"), cache=False)
        fake.done()
        return inventory, warnings, fake

    return run


def members(inventory, group):
    return sorted(h.name for h in inventory.groups[group].get_hosts())


def hv(inventory, host):
    return inventory.get_host(host).vars


def test_hosts_and_their_groups(run):
    inventory, warnings, fake = run(steps())
    assert not warnings
    assert members(inventory, "testudo_host") == ["db", "web1_44444444", "web1_77777777", "web2"]
    assert members(inventory, "site_hq") == ["ap1", "db", "web1_44444444", "web2"]  # scope, node, networks
    assert members(inventory, "zone_dmz") == ["ap1", "web1_44444444", "web2"]
    assert members(inventory, "tag_web") == ["web1_44444444"]
    assert members(inventory, "label_env_prod") == ["web1_44444444"]
    assert members(inventory, "host_group_webservers") == ["web1_44444444", "web2"]  # member and network
    assert members(inventory, "host_group_all_servers") == ["db", "web1_44444444", "web2"]  # nested
    assert "host_group_webservers" in [g.name for g in inventory.groups["host_group_all_servers"].child_groups]


def test_host_variables(run):
    inventory, warnings, fake = run(steps())
    web1 = hv(inventory, "web1_44444444")
    assert web1["ansible_host"] == "198.51.100.10"
    assert web1["testudo_name"] == "web1" and web1["testudo_id"] == WEB1
    assert web1["testudo_sites"] == ["hq"] and web1["testudo_zones"] == ["dmz"]
    assert web1["testudo_host_groups"] == ["all-servers", "webservers"]
    assert hv(inventory, "web2")["ansible_host"] == "198.51.100.11"  # a /32 is a single address
    assert hv(inventory, "db")["ansible_host"] == "db.example.org"  # a network: the FQDN instead


def test_devices(run):
    inventory, warnings, fake = run(steps())
    assert members(inventory, "testudo_device") == ["ap1"]  # sw1 is the host db; the neighbour was not polled
    assert hv(inventory, "ap1")["ansible_host"] == "198.51.100.40"
    assert hv(inventory, "ap1")["testudo_class"] == "access-point"
    assert hv(inventory, "db")["testudo_device"]["testudo_model"] == "C9300"
    assert members(inventory, "class_switch") == ["db"]
    assert "neighbour" not in inventory.hosts


def test_neighbours_on_request(run):
    inventory, warnings, fake = run(steps(), neighbours=True)
    assert "neighbour" in inventory.hosts and members(inventory, "class_router") == ["neighbour"]


def test_only_hosts(run):
    inventory, warnings, fake = run(steps(sources=("hosts",)), sources=["hosts"])
    assert "testudo_device" not in inventory.groups or members(inventory, "testudo_device") == []
    assert "web2" in inventory.hosts


def test_what_the_token_may_not_read_is_left_out(run):
    forbidden = {"error": "forbidden", "message": "needs discovery:read"}
    inventory, warnings, fake = run(steps(infra=(403, forbidden), host_groups=(403, {"error": "forbidden"})))
    assert "web2" in inventory.hosts and "ap1" not in inventory.hosts
    assert "host_group_webservers" not in inventory.groups
    assert len(warnings) == 2 and "discovery:read" in warnings[0]


def test_no_infrastructure_map(run):
    gone = {"error": "unavailable", "message": "this node keeps no infrastructure map"}
    inventory, warnings, fake = run(steps(infra=(503, gone)))
    assert "web2" in inventory.hosts and "infrastructure map" in warnings[0]


def test_hosts_are_required(run, monkeypatch):
    with pytest.raises(AnsibleParserError, match="reading hosts"):
        run([("GET", "hosts", 403, {}, {"error": "forbidden", "message": "needs hosts:read"})])


def test_compose_groups_and_keyed_groups(run):
    inventory, warnings, fake = run(
        steps(),
        compose={"ansible_user": trust_as_template("'admin' if 'web' in testudo_tags else 'ansible'")},
        groups={"production": trust_as_template("testudo_labels.env | default('') == 'prod'")},
        keyed_groups=[{"key": trust_as_template("testudo_kind"), "prefix": "kind"}],
        strict=True,
    )
    assert hv(inventory, "web1_44444444")["ansible_user"] == "admin"
    assert hv(inventory, "web2")["ansible_user"] == "ansible"
    assert members(inventory, "production") == ["web1_44444444"]
    assert members(inventory, "kind_device") == ["ap1"]


def test_verify_file():
    plugin = InventoryModule()
    assert not plugin.verify_file("/nonexistent/inventory.ini")
