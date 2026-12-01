# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations


class ModuleDocFragment:
    DOCUMENTATION = r"""
options:
  endpoint:
    description:
      - Base URL of the Testudo API, for example C(https://testudo.example.net:8443).
      - The path C(/api/v1) is added when it is missing.
      - If not set, the value of the E(TESTUDO_ENDPOINT) environment variable is used.
    type: str
    required: true
  token:
    description:
      - "API token, sent as C(Authorization: Bearer <token>)."
      - If not set, the value of the E(TESTUDO_TOKEN) environment variable is used.
    type: str
    required: true
  validate_certs:
    description:
      - Whether to verify the TLS certificate of the API.
      - If not set, the value of the E(TESTUDO_VALIDATE_CERTS) environment variable is used, and V(true) when that is unset.
    type: bool
  ca_path:
    description:
      - PEM file with the CA certificate(s) to trust for the API, instead of the system store.
    type: path
  timeout:
    description:
      - Seconds to wait for each request to the API.
      - Also the total time a write may spend retrying while another change waits
        for confirmation (HTTP 423) or the cluster has no leader (HTTP 503).
    type: int
    default: 120
notes:
  - The modules talk to the API from the host they run on, normally C(localhost).
  - Testudo accepts one unconfirmed change at a time. Plays that write to the same
    Testudo in parallel (several C(forks) or C(serial) batches) wait for each other
    through HTTP 423 retries, bounded by O(timeout); they do not fail because of it.
"""
