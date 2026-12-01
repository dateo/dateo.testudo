# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

DOCUMENTATION = r"""
name: testudo
short_description: Testudo hosts and discovered devices as an Ansible inventory
version_added: 0.2.0
description:
  - Builds an inventory from Testudo's C(host) objects and from the devices it discovered
    (the infrastructure map, C(GET /api/v1/infra)).
  - Groups the hosts by site, zone, host group, label and tag, and the devices by class;
    O(compose), O(groups) and O(keyed_groups) add variables and groups of your own.
  - Read-only. The token needs C(hosts:read); for the groupings also C(read) on sites,
    cluster nodes, interfaces, zones and host groups, and C(discovery:read) for the devices.
    What the token may not read is left out with a warning.
  - The inventory file must end in C(testudo.yml) or C(testudo.yaml).
author:
  - dateo (@dateo)
extends_documentation_fragment:
  - constructed
  - inventory_cache
options:
  plugin:
    description: The name of this plugin.
    type: str
    required: true
    choices: [dateo.testudo.testudo]
  endpoint:
    description:
      - Base URL of the Testudo API, for example C(https://testudo.example.net:8443).
      - The path C(/api/v1) is added when it is missing.
    type: str
    required: true
    env:
      - name: TESTUDO_ENDPOINT
  token:
    description:
      - "API token, sent as C(Authorization: Bearer <token>)."
      - Better given through the environment or Ansible Vault than written into the inventory file.
    type: str
    required: true
    env:
      - name: TESTUDO_TOKEN
  validate_certs:
    description: Whether to verify the TLS certificate of the API.
    type: bool
    default: true
    env:
      - name: TESTUDO_VALIDATE_CERTS
  ca_path:
    description: PEM file with the CA certificate(s) to trust for the API, instead of the system store.
    type: path
    env:
      - name: TESTUDO_CA_PATH
  timeout:
    description: Seconds to wait for each request to the API.
    type: int
    default: 120
  sources:
    description:
      - What becomes inventory hosts. V(hosts) are Testudo's C(host) objects, V(devices) the devices of
        the infrastructure map.
    type: list
    elements: str
    choices: [hosts, devices]
    default: [hosts, devices]
  neighbours:
    description:
      - Also add the devices of the infrastructure map that were not polled, only named by
        their neighbours (LLDP, CDP).
    type: bool
    default: false
notes:
  - A host's inventory name is its Testudo name. When several hosts share a name (in different
    scopes), each gets C(<name>_<first 8 characters of its ID>). A device whose name a host has
    already is added to that host, its variables under C(testudo_device).
  - C(ansible_host) is the first single address of the host (not a network or a range), else its
    first FQDN; for a device, its address.
"""

EXAMPLES = r"""
# The smallest testudo.yml takes every host and polled device, with the token from TESTUDO_TOKEN:
#
#   plugin: dateo.testudo.testudo
#   endpoint: https://testudo.example.net:8443
#
# This one takes only hosts, groups them further by their "env" label and by an "os" label,
# and sets a variable of its own:
plugin: dateo.testudo.testudo
endpoint: https://testudo.example.net:8443
sources: [hosts]
keyed_groups:
  - key: testudo_labels.env | default('none')
    prefix: env
compose:
  ansible_user: "'admin' if 'network' in testudo_tags else 'ansible'"
groups:
  linux: testudo_labels.os | default('') == 'linux'
"""

import ipaddress

from ansible.errors import AnsibleParserError
from ansible.plugins.inventory import BaseInventoryPlugin, Cacheable, Constructable

from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoClient, TestudoError

# Answers that mean "you may not, or there is nothing here": the grouping or source is skipped.
SKIPPABLE = (401, 403, 404, 503)


def _networks(values):
    """ipaddress networks of addresses and networks such as 10.0.0.1, 10.0.0.0/24, fd00::/64."""
    out = []
    for v in values or []:
        try:
            out.append(ipaddress.ip_network(str(v), strict=False))
        except ValueError:
            pass  # a range or a name
    return out


def _addresses(values):
    """ipaddress addresses of the single addresses among values (no networks or ranges)."""
    out = []
    for v in values or []:
        v = str(v)
        try:
            out.append(ipaddress.ip_address(v))
            continue
        except ValueError:
            pass
        try:
            net = ipaddress.ip_network(v, strict=False)
        except ValueError:
            continue
        if net.num_addresses == 1:
            out.append(net.network_address)
    return out


def _within(addresses, networks):
    return any(a in n for a in addresses for n in networks if a.version == n.version)


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    NAME = "dateo.testudo.testudo"

    def verify_file(self, path):
        return super().verify_file(path) and path.endswith(("testudo.yml", "testudo.yaml"))

    def parse(self, inventory, loader, path, cache=True):
        super().parse(inventory, loader, path, cache)
        self._read_config_data(path)
        key = self.get_cache_key(path)
        use_cache = self.get_option("cache") and cache
        update_cache = self.get_option("cache") and not cache
        data = None
        if use_cache:
            try:
                data = self._cache[key]
            except KeyError:
                update_cache = True
        if data is None:
            data = self._fetch()
        if update_cache:
            self._cache[key] = data
        self._populate(data)

    # --- reading -------------------------------------------------------------

    def _client(self):
        return TestudoClient(self.get_option("endpoint"), self.get_option("token"), self.get_option("validate_certs"),
                             self.get_option("ca_path"), self.get_option("timeout") or 120)

    def _optional(self, what, read):
        try:
            return read()
        except TestudoError as e:
            if e.status in SKIPPABLE:
                self.display.warning("testudo inventory: leaving out %s: %s" % (what, e.describe()))
                return None
            raise AnsibleParserError("testudo inventory: reading %s: %s" % (what, e.describe()))

    def _fetch(self):
        """Everything the inventory is made of, as plain data (so that it can be cached)."""
        client = self._client()
        sources = self.get_option("sources")
        data = dict(hosts=[], devices=[], host_groups=[], interfaces=[], zones=[], sites=[], nodes=[])
        if "hosts" in sources:
            try:
                data["hosts"] = client.list("hosts")
            except TestudoError as e:
                raise AnsibleParserError("testudo inventory: reading hosts: %s" % e.describe())
        if "devices" in sources:
            # No retries: a 503 here means "this node keeps no infrastructure map", not "no quorum".
            infra = self._optional("the discovered devices",
                                   lambda: client.request("GET", "infra", deadline=client.clock()).body) or {}
            data["devices"] = ((infra.get("map") or {}).get("devices")) or []
        for field, path, what in (("host_groups", "host-groups", "the host groups"),
                                  ("interfaces", "interfaces", "the zones (interfaces)"),
                                  ("zones", "zones", "the zones"),
                                  ("sites", "sites", "the sites"),
                                  ("nodes", "cluster-nodes", "the sites (cluster nodes)")):
            data[field] = self._optional(what, lambda p=path: client.list(p)) or []
        return {k: [o for o in v if isinstance(o, dict)] for k, v in data.items()}

    # --- building --------------------------------------------------------------

    def _group(self, name, host=None):
        group = self.inventory.add_group(self._sanitize_group_name(name))
        if host:
            self.inventory.add_host(host, group=group)
        return group

    def _populate(self, data):
        sites = {s["id"]: s.get("name") for s in data["sites"] if s.get("id")}
        site_nets = [(s.get("name"), n) for s in data["sites"] for n in _networks(s.get("networks"))]
        node_site = {n["id"]: n.get("site") for n in data["nodes"] if n.get("id")}
        zones = {z["id"]: z.get("name") for z in data["zones"] if z.get("id")}
        # (zone name, network) for the networks the interfaces of each zone are in
        zone_nets = [(zones[i["zone"]], n) for i in data["interfaces"] if i.get("zone") in zones
                     for n in _networks(i.get("addresses"))]

        def placed(addrs, nets, scope=None):
            """(site names, zone names) of a host or device."""
            site_names = set()
            level, dummy, ref = (scope or "global").partition(":")
            site_id = ref if level == "site" else node_site.get(ref) if level == "node" else None
            if site_id in sites:
                site_names.add(sites[site_id])
            for s, net in site_nets:
                if _within(addrs, [net]) or any(x.version == net.version and x.subnet_of(net) for x in nets):
                    site_names.add(s)
            return sorted(s for s in site_names if s), sorted(set(z for z, net in zone_nets if _within(addrs, [net])))

        count = {}
        for h in data["hosts"]:
            count[h.get("name")] = count.get(h.get("name"), 0) + 1
        hostvars = {}  # inventory name -> variables
        by_id = {}  # host object ID -> inventory name
        owner = {}  # device ID -> inventory name of the host that device is

        for h in data["hosts"]:
            if not h.get("name") or not h.get("id"):
                continue
            name = h["name"] if count[h["name"]] == 1 else "%s_%s" % (h["name"], h["id"][:8])
            by_id[h["id"]] = name
            addrs = _addresses(h.get("addresses"))
            site_names, zone_names = placed(addrs, _networks(h.get("addresses")), h.get("scope"))
            hv = dict(
                testudo_kind="host", testudo_id=h["id"], testudo_name=h["name"], testudo_scope=h.get("scope", "global"),
                testudo_addresses=h.get("addresses", []), testudo_fqdns=h.get("fqdns", []), testudo_mac=h.get("mac"),
                testudo_tags=h.get("tags", []), testudo_labels=h.get("labels", {}),
                testudo_description=h.get("description"), testudo_devices=h.get("devices", []),
                testudo_sites=site_names, testudo_zones=zone_names, testudo_host_groups=[],
            )
            if addrs:
                hv["ansible_host"] = str(addrs[0])
            elif h.get("fqdns"):
                hv["ansible_host"] = h["fqdns"][0]
            hostvars[name] = hv
            for d in h.get("devices") or []:
                owner[d] = name
            self.inventory.add_host(name, group=self._group("testudo_host"))
            for s in site_names:
                self._group("site_%s" % s, host=name)
            for z in zone_names:
                self._group("zone_%s" % z, host=name)
            for t in h.get("tags") or []:
                self._group("tag_%s" % t, host=name)
            for k, v in sorted((h.get("labels") or {}).items()):
                self._group("label_%s_%s" % (k, v), host=name)

        self._host_groups(data["host_groups"], data["hosts"], by_id, hostvars)

        for d in data["devices"]:
            if not d.get("name") or (not d.get("polled") and not self.get_option("neighbours")):
                continue
            device = dict(testudo_kind="device", testudo_id=d.get("id"), testudo_name=d["name"],
                          testudo_address=d.get("address"), testudo_class=d.get("class"), testudo_model=d.get("model"),
                          testudo_description=d.get("descr"), testudo_polled=bool(d.get("polled")),
                          testudo_polled_at=d.get("polled_at"), testudo_capabilities=d.get("caps", []),
                          testudo_tags=[], testudo_labels={})  # as hosts have, so expressions fit both
            name = owner.get(d.get("id")) or d["name"]
            if name in hostvars and hostvars[name]["testudo_kind"] == "host":
                hostvars[name]["testudo_device"] = device  # the host this device is
            else:
                addrs = _addresses([d.get("address")])
                device["testudo_sites"], device["testudo_zones"] = placed(addrs, [])
                if d.get("address"):
                    device["ansible_host"] = d["address"]
                hostvars[name] = device
                self.inventory.add_host(name, group=self._group("testudo_device"))
                for s in device["testudo_sites"]:
                    self._group("site_%s" % s, host=name)
                for z in device["testudo_zones"]:
                    self._group("zone_%s" % z, host=name)
            if d.get("class"):
                self._group("class_%s" % d["class"], host=name)

        strict = self.get_option("strict")
        for name, hv in hostvars.items():
            for k, v in hv.items():
                self.inventory.set_variable(name, k, v)
            self._set_composite_vars(self.get_option("compose"), hv, name, strict=strict)
            self._add_host_to_composed_groups(self.get_option("groups"), hv, name, strict=strict)
            self._add_host_to_keyed_groups(self.get_option("keyed_groups"), hv, name, strict=strict)

    def _host_groups(self, groups, hosts, by_id, hostvars):
        """host_group_<name> groups: their hosts, the hosts in their networks, nested groups as children."""
        names = {g["id"]: g.get("name") for g in groups if g.get("id") and g.get("name")}
        for g in groups:
            if g.get("id") not in names:
                continue
            group = self._group("host_group_%s" % names[g["id"]])
            members = g.get("members") or []
            nets = _networks([m for m in members if m not in by_id and m not in names])
            inside = [by_id[m] for m in members if m in by_id]
            inside += [by_id[h["id"]] for h in hosts
                       if h.get("id") in by_id and nets and _within(_addresses(h.get("addresses")), nets)]
            for name in sorted(set(inside)):
                self.inventory.add_host(name, group=group)
            for m in members:
                if m in names:
                    self.inventory.add_child(group, self._group("host_group_%s" % names[m]))
        # testudo_host_groups: every host group a host is in, nested ones included
        for name, hv in hostvars.items():
            host = self.inventory.get_host(name)
            found = [g.name for g in host.get_groups() if g.name.startswith("host_group_")]
            hv["testudo_host_groups"] = sorted(names[i] for i in names
                                               if self._sanitize_group_name("host_group_%s" % names[i]) in found)
