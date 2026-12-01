# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The certificate module: create_with steps chosen by source, the write-only key, fixed fields."""

from __future__ import annotations

from ansible_collections.dateo.testudo.plugins.modules import certificate

C1 = "66666666-6666-4666-8666-666666666666"
APPLIED = {"Testudo-Applied-Directly": "9", "ETag": '"2"'}
CHAIN = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"
KEY = "-----BEGIN PRIVATE KEY-----\nMIGH\n-----END PRIVATE KEY-----\n"
ISSUED = {"id": C1, "name": "intra", "source": "internal_ca", "domains": ["intra.example.org"], "scope": "global",
          "chain_pem": CHAIN, "key_ref": "********", "not_after": "2027-03-01T00:00:00Z", "version": 1}


def test_internal_ca_is_issued_before_the_create(run_module):
    result, failed, fake = run_module(certificate.main, {"name": "intra", "source": "internal_ca",
                                                         "domains": ["intra.example.org"]}, [
        ("GET", "certificates", 200, {}, []),
        ("POST", "pki/issue", 201, {}, {"source": "internal_ca", "chain_pem": CHAIN, "key_ref": "cert-1a2b",
                                        "not_after": "2027-03-01T00:00:00Z"}),
        ("POST", "certificates", 201, APPLIED, ISSUED),
    ])
    assert not failed and result["changed"]
    assert fake.calls[1]["body"] == {"domains": ["intra.example.org"]}
    body = fake.calls[2]["body"]
    assert body["chain_pem"] == CHAIN and body["key_ref"] == "cert-1a2b"
    assert body["not_after"] == "2027-03-01T00:00:00Z"  # Testudo keeps what the client sends
    assert result["object"]["key_ref"] == "********"


def test_import_sends_the_key_once(run_module):
    args = {"name": "shop", "source": "import", "domains": ["shop.example.org"], "chain_pem": CHAIN, "key_pem": KEY}
    result, failed, fake = run_module(certificate.main, args, [
        ("GET", "certificates", 200, {}, []),
        ("POST", "pki/import", 201, {}, {"source": "import", "chain_pem": CHAIN, "key_ref": "cert-3c4d",
                                         "not_after": "2027-03-01T00:00:00Z"}),
        ("POST", "certificates", 201, APPLIED, dict(ISSUED, name="shop", source="import")),
    ])
    assert not failed and result["changed"]
    assert fake.calls[1]["body"] == {"chain_pem": CHAIN, "key_pem": KEY}
    assert "key_pem" not in fake.calls[2]["body"] and fake.calls[2]["body"]["key_ref"] == "cert-3c4d"
    assert KEY not in repr(result)


def test_import_without_the_key_is_refused_before_any_write(run_module):
    args = {"name": "shop", "source": "import", "domains": ["shop.example.org"], "chain_pem": CHAIN}
    result, failed, fake = run_module(certificate.main, args, [("GET", "certificates", 200, {}, [])])
    assert failed and "also give: key_pem" in result["msg"]


def test_acme_takes_no_step(run_module):
    args = {"name": "www", "source": "acme", "domains": ["www.example.org"], "challenge": "http-01",
            "email": "hostmaster@example.org"}
    result, failed, fake = run_module(certificate.main, args, [
        ("GET", "certificates", 200, {}, []),
        ("POST", "certificates", 201, APPLIED, dict(args, id=C1, scope="global")),
    ])
    assert not failed and fake.paths() == ["GET certificates", "POST certificates"]


def test_check_mode_asks_for_nothing(run_module):
    result, failed, fake = run_module(certificate.main, {"name": "intra", "source": "internal_ca",
                                                         "domains": ["intra.example.org"]},
                                      [("GET", "certificates", 200, {}, [])], check=True)
    assert not failed and result["changed"] and len(fake.calls) == 1


def test_the_same_certificate_again_is_unchanged(run_module):
    result, failed, fake = run_module(certificate.main, {"name": "intra", "source": "internal_ca",
                                                         "domains": ["intra.example.org"]}, [
        ("GET", "certificates", 200, {}, [ISSUED]),
        ("GET", "certificates/" + C1, 200, {"ETag": '"1"'}, ISSUED),
    ])
    assert not failed and not result["changed"]


def test_fixed_fields_cannot_change(run_module):
    result, failed, fake = run_module(certificate.main, {"name": "intra", "domains": ["intra2.example.org"]}, [
        ("GET", "certificates", 200, {}, [ISSUED]),
        ("GET", "certificates/" + C1, 200, {"ETag": '"1"'}, ISSUED),
    ])
    assert failed and "domains cannot change on an existing certificate" in result["msg"]
    assert [c["method"] for c in fake.calls] == ["GET", "GET"]


def test_other_fields_change_and_keep_the_key(run_module):
    result, failed, fake = run_module(certificate.main, {"name": "intra", "description": "the intranet"}, [
        ("GET", "certificates", 200, {}, [ISSUED]),
        ("GET", "certificates/" + C1, 200, {"ETag": '"1"'}, ISSUED),
        ("PUT", "certificates/" + C1, 200, APPLIED, dict(ISSUED, description="the intranet", version=2)),
    ])
    assert not failed and result["changed"]
    assert fake.calls[-1]["body"]["key_ref"] == "********"  # the mask keeps the stored key
    assert fake.calls[-1]["body"]["not_after"] == "2027-03-01T00:00:00Z"  # and not_after goes back


def test_the_diff_masks_what_the_step_filled(run_module):
    result, failed, fake = run_module(certificate.main, {"name": "intra", "source": "internal_ca",
                                                         "domains": ["intra.example.org"]}, [
        ("GET", "certificates", 200, {}, []),
        ("POST", "pki/issue", 201, {}, {"source": "internal_ca", "chain_pem": CHAIN, "key_ref": "cert-1a2b",
                                        "not_after": "2027-03-01T00:00:00Z"}),
        ("POST", "certificates", 201, APPLIED, ISSUED),
    ], diff=True)
    assert not failed
    after = result["diff"]["after"]
    assert after["key_ref"] == "********" and after["chain_pem"] == CHAIN
    assert "cert-1a2b" not in repr(result)
