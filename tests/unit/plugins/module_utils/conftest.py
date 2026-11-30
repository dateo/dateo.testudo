# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import pytest

from ansible_collections.dateo.testudo.plugins.module_utils import client as client_mod
from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoClient

from .fake_api import BASE, FakeAPI, FakeClock


@pytest.fixture
def api(monkeypatch):
    """api(steps) installs a FakeAPI and returns (client, fake, clock)."""

    def make(steps, timeout=60):
        fake = FakeAPI(steps)
        clock = FakeClock()
        monkeypatch.setattr(client_mod, "open_url", fake)
        c = TestudoClient(BASE, "tok", timeout=timeout, sleep=clock.sleep, clock=clock)
        return c, fake, clock

    return make
