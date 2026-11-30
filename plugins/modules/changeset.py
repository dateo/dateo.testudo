#!/usr/bin/python
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

DOCUMENTATION = r"""
module: changeset
short_description: Open, inspect or discard a Testudo change set
version_added: 0.1.0
description:
  - A change set collects writes without applying them. Give its O(id) to the
    C(changeset) option of other dateo.testudo modules, then apply all of them
    as one transaction with M(dateo.testudo.apply).
  - With O(state=present) and O(name), opens a new, empty change set and returns its O(id).
    Every run opens a new one; change sets are meant to live for one play.
  - With O(state=present) and O(id), returns the change set and the changes it would make.
  - With O(state=absent) and O(id), discards the change set without applying it.
author:
  - dateo (@dateo)
extends_documentation_fragment:
  - dateo.testudo.connection
options:
  name:
    description:
      - Name of a new change set (at most 80 characters), shown in the Testudo console.
      - Required to open a change set.
    type: str
  id:
    description:
      - ID of an existing change set.
    type: str
  state:
    description:
      - V(present) opens a change set (with O(name)) or reads one (with O(id)).
      - V(absent) discards the change set O(id).
    type: str
    choices: [present, absent]
    default: present
attributes:
  check_mode:
    description: Can run in check_mode and return changed status prediction without modifying target.
    support: full
    details: In check mode no change set is opened, and RV(id) is not returned.
  diff_mode:
    description: Will return details on what has changed (or possibly needs changing in check_mode), when in diff mode.
    support: full
    details: With O(id), shows the changes recorded in the change set.
seealso:
  - module: dateo.testudo.apply
"""

EXAMPLES = r"""
- name: Open a change set
  dateo.testudo.changeset:
    name: "web rollout {{ ansible_date_time.iso8601 }}"
  register: cs

- name: Record a change in it
  dateo.testudo.zone:
    name: dmz
    default_action: drop
    changeset: "{{ cs.id }}"

- name: Show what it would change
  dateo.testudo.changeset:
    id: "{{ cs.id }}"
  register: pending_changes

- name: Discard it
  dateo.testudo.changeset:
    id: "{{ cs.id }}"
    state: absent
"""

RETURN = r"""
id:
  description: ID of the change set. Pass it to the C(changeset) option of other modules.
  returned: when O(state=present), except in check mode for a new change set
  type: str
  sample: 3b9b8b5e-4f71-4c0e-9b7a-2f9c1f4a8a10
changeset:
  description: The change set.
  returned: when O(state=present), except in check mode for a new change set
  type: dict
  contains:
    id:
      description: ID of the change set.
      type: str
    name:
      description: Name of the change set.
      type: str
    owner:
      description: Who opened the change set.
      type: str
    version:
      description: Version of the change set; it grows with every write recorded in it.
      type: int
    updated_at:
      description: When the change set last changed.
      type: str
    changes:
      description:
        - What applying the change set would change, with secrets masked.
        - Each item has C(type) (V(create), V(update) or V(delete)), C(kind), C(id), C(name), C(before) and C(after).
      type: list
      elements: dict
    problem:
      description: Why the change set no longer applies cleanly, if it does not.
      type: str
      returned: when there is a problem
  sample:
    id: 3b9b8b5e-4f71-4c0e-9b7a-2f9c1f4a8a10
    name: web rollout
    owner: ansible
    version: 3
    updated_at: "2026-11-30T18:00:00Z"
    changes:
      - type: create
        kind: zone
        id: 0d3c8e3e-2b46-4c41-a2a4-4a6f2b1c9a77
        name: dmz
        after: {name: dmz, default_action: drop}
"""

from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoError
from ansible_collections.dateo.testudo.plugins.module_utils.module import change_diff, run, testudo_module

PATH = "changesets"


def _view(cs):
    cs = dict(cs or {})
    cs.pop("ops", None)  # stored ops may hold secrets; the server leaves them out anyway
    return cs


def _get(client, cs_id):
    return client.request("GET", "%s/%s" % (PATH, cs_id)).body


def main_present(module, client):
    p = module.params
    if p["id"]:
        cs = _view(_get(client, p["id"]))
        result = dict(changed=False, id=cs.get("id"), changeset=cs)
        if module._diff:
            result["diff"] = change_diff(cs.get("changes"))
        module.exit_json(**result)

    if module.check_mode:
        module.exit_json(changed=True)
    cs = _view(client.request("POST", PATH, body={"name": p["name"]}).body)
    module.exit_json(changed=True, id=cs.get("id"), changeset=cs)


def main_absent(module, client):
    cs_id = module.params["id"]
    try:
        _get(client, cs_id)
    except TestudoError as e:
        if e.status == 404:
            module.exit_json(changed=False)
        raise
    if not module.check_mode:
        client.request("DELETE", "%s/%s" % (PATH, cs_id))
    module.exit_json(changed=True)


def main():
    module = testudo_module(
        dict(
            name=dict(type="str"),
            id=dict(type="str"),
            state=dict(type="str", choices=["present", "absent"], default="present"),
        ),
        required_if=[("state", "absent", ["id"])],
        required_one_of=[("name", "id")],
        mutually_exclusive=[("name", "id")],
        supports_check_mode=True,
    )

    def body(module, client):
        if module.params["state"] == "absent":
            main_absent(module, client)
        else:
            main_present(module, client)

    run(module, body)


if __name__ == "__main__":
    main()
