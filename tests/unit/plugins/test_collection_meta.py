# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import os

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _load(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_galaxy_identity():
    galaxy = _load("galaxy.yml")
    assert galaxy["namespace"] == "dateo"
    assert galaxy["name"] == "testudo"


def test_requires_ansible():
    assert _load("meta/runtime.yml")["requires_ansible"] == ">=2.16.0"
