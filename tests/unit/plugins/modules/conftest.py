# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import contextlib
import json

import pytest

from ansible.module_utils import basic
from ansible.module_utils.common.text.converters import to_bytes

from ansible_collections.dateo.testudo.plugins.module_utils import client as client_mod

from ..module_utils.fake_api import BASE, FakeAPI

try:  # ansible-core 2.19 and later
    from ansible.module_utils.testing import patch_module_args
except ImportError:
    patch_module_args = None


class Exit(Exception):
    def __init__(self, result, failed):
        super().__init__(result)
        self.result = result
        self.failed = failed


@contextlib.contextmanager
def _module_args(args):
    if patch_module_args is not None:
        with patch_module_args(args):
            yield
        return
    args = dict(args, _ansible_remote_tmp="/tmp", _ansible_keep_remote_files=False)
    old = basic._ANSIBLE_ARGS
    basic._ANSIBLE_ARGS = to_bytes(json.dumps({"ANSIBLE_MODULE_ARGS": args}))
    try:
        yield
    finally:
        basic._ANSIBLE_ARGS = old


@pytest.fixture
def run_module(monkeypatch):
    """run_module(main, args, steps, check=False, diff=False) -> (result, failed, fake)."""

    def exit_json(self, **kwargs):
        raise Exit(kwargs, False)

    def fail_json(self, **kwargs):
        raise Exit(kwargs, True)

    monkeypatch.setattr(basic.AnsibleModule, "exit_json", exit_json)
    monkeypatch.setattr(basic.AnsibleModule, "fail_json", fail_json)
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: None)

    def run(main, args, steps, check=False, diff=False):
        fake = FakeAPI(steps)
        monkeypatch.setattr(client_mod, "open_url", fake)
        args = dict(dict(endpoint=BASE, token="tok"), **args)
        if check:
            args["_ansible_check_mode"] = True
        if diff:
            args["_ansible_diff"] = True
        with _module_args(args):
            with pytest.raises(Exit) as e:
                main()
        fake.done()
        return e.value.result, e.value.failed, fake

    return run
