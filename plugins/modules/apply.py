#!/usr/bin/python
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

DOCUMENTATION = r"""
module: apply
short_description: Apply Testudo change sets, or confirm or roll back the pending change
version_added: 0.1.0
description:
  - With O(action=apply), applies one or more change sets (see M(dateo.testudo.changeset)) as one
    transaction. Testudo then waits for a confirmation and rolls the change back by itself when
    none arrives in time (60 seconds by default).
  - With O(confirm=true) (the default), the module confirms the change at once.
    With O(confirm=false), it leaves the change pending and returns RV(pending), so that later
    tasks can check that the managed systems are still reachable before a final task with
    O(action=confirm) (or O(action=rollback)) settles it.
  - Change sets that would change nothing are discarded, and the task reports no change.
  - A change set is removed by Testudo once it has been applied.
  - With O(action=confirm) or O(action=rollback), settles the change that is pending now.
    Give O(expect_index) (the RV(pending.index) of the apply task) so that the module never
    settles another actor's change.
author:
  - dateo (@dateo)
extends_documentation_fragment:
  - dateo.testudo.connection
options:
  action:
    description:
      - V(apply) applies O(changesets).
      - V(confirm) confirms the pending change; V(rollback) rolls it back.
    type: str
    choices: [apply, confirm, rollback]
    default: apply
  changesets:
    description:
      - IDs of the change sets to apply together. Required with O(action=apply).
    type: list
    elements: str
  note:
    description:
      - Note stored with the change in Testudo's history (O(action=apply)), or the reason
        of the rollback (O(action=rollback)).
    type: str
  confirm:
    description:
      - Whether to confirm the applied change at once (O(action=apply)).
      - With V(false), the change stays pending until a task with O(action=confirm) or O(action=rollback),
        or until Testudo rolls it back after its deadline.
    type: bool
    default: true
  rollback_on_failure:
    description:
      - When confirming fails, roll the change back at once instead of waiting for Testudo to do
        it at the deadline. Only a change that is still ours is rolled back.
    type: bool
    default: true
  expect_index:
    description:
      - Index of the change that must be pending (O(action=confirm) and O(action=rollback)).
      - The module fails instead of settling a different change, or when nothing is pending.
      - Without it, the module settles whatever change is pending.
    type: int
attributes:
  check_mode:
    description: Can run in check_mode and return changed status prediction without modifying target.
    support: full
    details:
      - With O(action=apply), shows the plan (C(POST /plan)) instead of applying it.
      - With O(action=confirm) or O(action=rollback), only checks what is pending.
  diff_mode:
    description: Will return details on what has changed (or possibly needs changing in check_mode), when in diff mode.
    support: full
    details: Shows each object the change sets create, update or delete.
notes:
  - Testudo accepts one unconfirmed change at a time. While another actor's change is pending,
    O(action=apply) waits (HTTP 423) up to O(timeout) seconds.
seealso:
  - module: dateo.testudo.changeset
"""

EXAMPLES = r"""
# Apply three filter rules as one change, keep it pending, check that SSH
# still answers, and only then confirm. When the play stops before the last
# task, Testudo rolls the change back by itself.
- name: Open web access in one transaction
  hosts: localhost
  gather_facts: false
  module_defaults:
    group/dateo.testudo.testudo:
      endpoint: https://testudo.example.net:8443
      token: "{{ lookup('ansible.builtin.env', 'TESTUDO_TOKEN') }}"
  tasks:
    - name: Open a change set
      dateo.testudo.changeset:
        name: web access
      register: cs

    - name: Record the filter rules in it
      dateo.testudo.filter_rule:
        name: "{{ item.name }}"
        action: accept
        protocol: tcp
        enabled: true
        from_zones: [wan]
        to_zones: [dmz]
        services: [{ref: "{{ item.service }}"}]
        changeset: "{{ cs.id }}"
      loop:
        - {name: web-http, service: http}
        - {name: web-https, service: https}
        - {name: web-ssh-bastion, service: ssh}

    - name: Apply the change set, but do not confirm yet
      dateo.testudo.apply:
        changesets: ["{{ cs.id }}"]
        note: web access
        confirm: false
      register: applied

    - name: Check that the bastion still answers on SSH
      ansible.builtin.wait_for:
        host: bastion.example.net
        port: 22
        timeout: 30
      when: applied.pending is defined

    - name: Confirm the change
      dateo.testudo.apply:
        action: confirm
        expect_index: "{{ applied.pending.index }}"
      when: applied.pending is defined

- name: Other uses of dateo.testudo.apply
  hosts: localhost
  gather_facts: false
  tasks:
    - name: Apply and confirm in one task
      dateo.testudo.apply:
        changesets: ["{{ cs.id }}"]

    - name: Preview a change set (check mode shows the plan)
      dateo.testudo.apply:
        changesets: ["{{ cs.id }}"]
      check_mode: true
      diff: true

    - name: Roll back the pending change
      dateo.testudo.apply:
        action: rollback
        expect_index: "{{ applied.pending.index }}"
        note: SSH check failed
"""

RETURN = r"""
changes:
  description:
    - What the change sets change (O(action=apply)), with secrets masked.
    - Each item has C(type) (V(create), V(update) or V(delete)), C(kind), C(id), C(name), C(before) and C(after).
  returned: when O(action=apply)
  type: list
  elements: dict
  sample:
    - type: create
      kind: filter_rule
      id: 7a1f0c64-3a51-4b0e-8f0a-0f1f5d2a3c11
      name: web-https
      after: {name: web-https, action: accept, protocol: tcp}
rendered:
  description: The configuration each stage would render, as the plan shows it.
  returned: when O(action=apply) in check mode
  type: dict
impact:
  description: Whether the change will wait for confirmation, and why.
  returned: when O(action=apply) in check mode and Testudo reports it
  type: dict
pending:
  description:
    - The change that waits for confirmation.
    - After O(action=apply) with O(confirm=false), this is the change just applied. Pass its C(index) to
      O(expect_index) of the confirming task.
    - After O(action=confirm) or O(action=rollback), the change that was settled.
  returned: when a change is or was pending
  type: dict
  contains:
    index:
      description: Index of the change in Testudo's history.
      type: int
    actor:
      description: Who applied the change.
      type: str
    deadline:
      description: When Testudo rolls the change back unless it is confirmed (RFC 3339).
      type: str
    note:
      description: Note of the change.
      type: str
  sample:
    index: 42
    actor: ansible
    deadline: "2026-11-30T18:01:00Z"
    note: web access
apply:
  description: How the change was applied.
  returned: when O(action=apply) applied a change
  type: dict
  contains:
    index:
      description: Index of the change.
      type: int
      returned: when the change waited for confirmation
    confirmed:
      description: Whether the module confirmed the change.
      type: bool
      returned: when the change waited for confirmation
    applied_directly:
      description: The change altered nothing running, so it needed no confirmation.
      type: bool
      returned: when true
discarded:
  description: IDs of change sets that were discarded because they change nothing.
  returned: when O(action=apply) found nothing to change
  type: list
  elements: str
"""

from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoError
from ansible_collections.dateo.testudo.plugins.module_utils.module import change_diff, run, testudo_module
from ansible_collections.dateo.testudo.plugins.module_utils.write import Writer


def _changes(client, changesets):
    """The combined changes of the change sets; fails on a change set with a problem."""
    changes = []
    for cs_id in changesets:
        cs = client.request("GET", "changesets/%s" % cs_id).body or {}
        if cs.get("problem"):
            raise TestudoError("change set %s (%s) does not apply: %s" % (cs_id, cs.get("name", "?"), cs["problem"]),
                               code="changeset_problem")
        changes.extend(cs.get("changes") or [])
    return changes


def do_apply(module, client):
    p = module.params
    changesets = p["changesets"]
    changes = _changes(client, changesets)
    diff = change_diff(changes) if module._diff else None

    if not changes:
        discarded = []
        for cs_id in changesets:
            if not module.check_mode:
                try:
                    client.request("DELETE", "changesets/%s" % cs_id)
                except TestudoError as e:
                    if e.status != 404:
                        raise
            discarded.append(cs_id)
        module.exit_json(changed=False, changes=[], discarded=discarded)

    if module.check_mode:
        body = {"changesets": changesets}
        if p["note"]:
            body["note"] = p["note"]
        plan = client.request("POST", "plan", body=body).body or {}
        result = dict(changed=bool(plan.get("changes")), changes=plan.get("changes") or [],
                      rendered=plan.get("rendered") or {})
        if plan.get("impact") is not None:
            result["impact"] = plan["impact"]
        if module._diff:
            result["diff"] = change_diff(plan.get("changes"))
        module.exit_json(**result)

    writer = Writer(client, rollback_on_failure=p["rollback_on_failure"])
    r = writer.apply(changesets, note=p["note"], confirm=p["confirm"])
    result = dict(changed=True, changes=changes, **r.result())
    pending = (r.object or {}).get("pending")
    if r.pending_index is not None and isinstance(pending, dict):
        if not pending.get("deadline") and r.confirm_by:
            pending["deadline"] = r.confirm_by
        result["pending"] = pending
    if diff is not None:
        result["diff"] = diff
    module.exit_json(**result)


def do_settle(module, client):
    p = module.params
    action = p["action"]
    expect = p["expect_index"]
    pending = client.apply_status().get("pending")
    if not isinstance(pending, dict):
        if expect is not None:
            module.fail_json(
                msg="change %d is not pending any more: Testudo rolled it back after its deadline, "
                    "or someone else confirmed or rolled it back" % expect,
                error="nothing_pending",
            )
        module.exit_json(changed=False, msg="no change is waiting for confirmation")
    if expect is not None and pending.get("index") != expect:
        module.fail_json(
            msg="change %s by %s is pending, not change %d; not settling another actor's change"
                % (pending.get("index"), pending.get("actor"), expect),
            error="foreign_pending", pending=pending,
        )
    index = pending.get("index")
    if not module.check_mode:
        writer = Writer(client, rollback_on_failure=p["rollback_on_failure"])
        if action == "confirm":
            writer.confirm(index, pending.get("deadline"))
        else:
            writer.rollback(index, reason=p["note"])
    module.exit_json(changed=True, pending=pending)


def main():
    module = testudo_module(
        dict(
            action=dict(type="str", choices=["apply", "confirm", "rollback"], default="apply"),
            changesets=dict(type="list", elements="str"),
            note=dict(type="str"),
            confirm=dict(type="bool", default=True),
            rollback_on_failure=dict(type="bool", default=True),
            expect_index=dict(type="int"),
        ),
        required_if=[("action", "apply", ["changesets"])],
        supports_check_mode=True,
    )
    p = module.params
    if p["action"] != "apply" and p["changesets"]:
        module.fail_json(msg="changesets is only used with action=apply")
    if p["action"] == "apply" and p["expect_index"] is not None:
        module.fail_json(msg="expect_index is only used with action=confirm or action=rollback")

    run(module, do_apply if p["action"] == "apply" else do_settle)


if __name__ == "__main__":
    main()
