# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The oidc_provider module: a client secret stored by a create_with step, and rotated."""

from __future__ import annotations

from ansible_collections.dateo.testudo.plugins.modules import oidc_provider

O1 = "77777777-7777-4777-8777-777777777777"
APPLIED = {"Testudo-Applied-Directly": "9", "ETag": '"2"'}
ARGS = {"name": "entra", "issuer": "https://idp.example.org", "client_id": "testudo",
        "redirect_url": "https://fw.example.org/oidc/callback", "client_secret": "s3cret-one"}
STORED = {"id": O1, "name": "entra", "issuer": "https://idp.example.org", "client_id": "testudo",
          "redirect_url": "https://fw.example.org/oidc/callback", "scope": "global",
          "client_secret_ref": "********", "version": 1}


def test_create_stores_the_secret_first(run_module):
    result, failed, fake = run_module(oidc_provider.main, ARGS, [
        ("GET", "oidc-providers", 200, {}, []),
        ("POST", "oidc/client-secret", 201, {}, {"client_secret_ref": "oidc-1a2b"}),
        ("POST", "oidc-providers", 201, APPLIED, STORED),
    ])
    assert not failed and result["changed"]
    assert fake.calls[1]["body"] == {"secret": "s3cret-one"}
    assert fake.calls[2]["body"]["client_secret_ref"] == "oidc-1a2b"
    assert "s3cret-one" not in repr(result) and "oidc-1a2b" not in repr(result)


def test_the_secret_is_not_sent_again(run_module):
    result, failed, fake = run_module(oidc_provider.main, ARGS, [
        ("GET", "oidc-providers", 200, {}, [STORED]),
        ("GET", "oidc-providers/" + O1, 200, {"ETag": '"1"'}, STORED),
    ])
    assert not failed and not result["changed"]


def test_rotate_with_update_secret_always(run_module):
    args = dict(ARGS, client_secret="s3cret-two", update_secret="always")
    result, failed, fake = run_module(oidc_provider.main, args, [
        ("GET", "oidc-providers", 200, {}, [STORED]),
        ("GET", "oidc-providers/" + O1, 200, {"ETag": '"1"'}, STORED),
        ("POST", "oidc/client-secret", 201, {}, {"client_secret_ref": "oidc-3c4d"}),
        ("PUT", "oidc-providers/" + O1, 200, APPLIED, dict(STORED, version=2)),
    ])
    assert not failed and result["changed"]
    assert fake.calls[2]["body"] == {"secret": "s3cret-two"}
    assert fake.calls[3]["body"]["client_secret_ref"] == "oidc-3c4d"  # the new entry, not the mask


def test_rotate_in_check_mode_stores_nothing(run_module):
    args = dict(ARGS, client_secret="s3cret-two", update_secret="always")
    result, failed, fake = run_module(oidc_provider.main, args, [
        ("GET", "oidc-providers", 200, {}, [STORED]),
        ("GET", "oidc-providers/" + O1, 200, {"ETag": '"1"'}, STORED),
    ], check=True)
    assert not failed and result["changed"]


def test_update_keeps_the_stored_secret(run_module):
    args = {"name": "entra", "groups_claim": "groups"}
    result, failed, fake = run_module(oidc_provider.main, args, [
        ("GET", "oidc-providers", 200, {}, [STORED]),
        ("GET", "oidc-providers/" + O1, 200, {"ETag": '"1"'}, STORED),
        ("PUT", "oidc-providers/" + O1, 200, APPLIED, dict(STORED, groups_claim="groups", version=2)),
    ])
    assert not failed and result["changed"]
    assert fake.calls[-1]["body"]["client_secret_ref"] == "********"
