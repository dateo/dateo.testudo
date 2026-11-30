# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""What every dateo.testudo module does around its own logic."""

from __future__ import annotations

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.dateo.testudo.plugins.module_utils.client import (
    TestudoClient,
    TestudoError,
    connection_argument_spec,
)


def testudo_module(argument_spec, **kwargs):
    """An AnsibleModule with the connection options added."""
    spec = connection_argument_spec()
    spec.update(argument_spec)
    return AnsibleModule(argument_spec=spec, **kwargs)


def run(module, main):
    """Call main(module, client) and turn a TestudoError into fail_json."""
    try:
        main(module, TestudoClient.from_module(module))
    except TestudoError as e:
        module.fail_json(msg=e.describe(), **e.result())


def change_diff(changes):
    """--diff output for the changes of a plan or a change set."""
    out = []
    for c in changes or []:
        label = "%s %s %s" % (c.get("type", "?"), c.get("kind", "?"), c.get("name") or c.get("id", ""))
        out.append(dict(
            before_header=label,
            after_header=label,
            before=c.get("before") or {},
            after=c.get("after") or {},
        ))
    return out
