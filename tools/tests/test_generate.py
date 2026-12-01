# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Golden-file tests of tools/generate.py.

    pytest tools/tests                         run them
    UPDATE_GOLDEN=1 pytest tools/tests         rewrite tools/tests/golden from the generator

The fixture schema (tools/tests/fixture/openapi.json) holds one kind, widget,
that uses every construct tools/schema_inventory.py finds in Testudo's schema.
"""

from __future__ import annotations

import copy
import difflib
import importlib.util
import json
import os

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIXTURE = HERE / "fixture"
GOLDEN = HERE / "golden"

_spec = importlib.util.spec_from_file_location("generate", HERE.parent / "generate.py")
generate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate)


def _kinds(schema=FIXTURE / "openapi.json", kinds=FIXTURE / "kinds.yaml"):
    return generate.load(schema, kinds)


SHEBANG = "#!/usr/bin/python\n"


def test_golden_files(tmp_path):
    """The golden files hold the output without its shebang line, which ansible-test
    sanity would refuse outside plugins/modules."""
    files = generate.outputs(_kinds(), tmp_path)
    assert {p.name for p in files} == {"widget.py", "widget_info.py"}
    for path, text in sorted(files.items()):
        assert text.startswith(SHEBANG)
        text = text[len(SHEBANG):]
        golden = GOLDEN / (path.name + ".golden")
        if os.environ.get("UPDATE_GOLDEN"):
            golden.write_text(text)
        want = golden.read_text()
        assert text == want, "".join(difflib.unified_diff(want.splitlines(True), text.splitlines(True),
                                                          str(golden), "generated"))


def test_golden_module_compiles():
    for golden in GOLDEN.glob("*.golden"):
        compile(golden.read_text(), str(golden), "exec")


def test_mapping_details():
    (widget,) = _kinds()
    k = widget.kind_dict()
    assert k["path"] == "widgets"
    assert k["read_only"] == ["id", "made_with", "token_ref", "version"]
    assert "id" not in widget.fields and "version" not in widget.argument_spec()  # read-only: no options
    assert k["required"] == ["mode", "name", "scope"]
    assert k["secrets"] == ["api_key", "links[].secret", "token_ref"]
    assert k["maps"] == ["labels", "overrides[].values"]
    assert k["refs"]["peers[]"]["kinds"] == [["widget", "widgets"], ["gadget", "gadget-things"]]
    assert k["refs"]["peers[]"]["keep"] == "^([0-9a-fA-F-]{36}|self)$"
    spec = widget.argument_spec()
    assert spec["api_key"]["no_log"] is True
    assert spec["key_id"]["no_log"] is False
    assert spec["links"]["options"]["secret"]["no_log"] is True
    assert spec["options"]["required_if"] == [["color", "red", ["path"]]]
    assert spec["options"]["options"]["size"]["required"] is True
    assert "fetched_at" not in spec["options"]["options"]
    assert widget.constraints == {
        "mutually_exclusive": [["gateway", "gateway_group"]],
        "required_by": {"mail_to": ["mail_from"]},
        "required_if": [["mode", "fancy", ["url"]]],
    }
    assert widget.unmapped == ["gateway x-required-without GatewayGroup (left to the server)"]


def test_match_override():
    (widget,) = _kinds()
    spec = widget.argument_spec()["sources"]
    assert spec["elements"] == "dict"
    assert spec["options"] == {"literal": {"type": "str"}, "negate": {"type": "bool"}, "ref": {"type": "str"}}
    assert spec["mutually_exclusive"] == [["literal", "ref"]] and spec["required_one_of"] == [["literal", "ref"]]
    assert widget.kind_dict()["refs"]["sources[].ref"]["kinds"] == [["gadget", "gadget-things"], ["widget", "widgets"]]
    assert "sources[]" not in widget.kind_dict()["refs"]


def test_match_override_is_refused_once_the_schema_describes_objects(tmp_path):
    def fixed(doc):
        doc["components"]["schemas"]["Widget"]["properties"]["sources"]["items"] = {
            "type": "object", "properties": {"ref": {"type": "string"}}}

    with pytest.raises(generate.SchemaError, match="drop the override"):
        _kinds(_with_schema(tmp_path, fixed))


def test_match_override_of_an_unknown_field(tmp_path):
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("kinds:\n  widget:\n    matches: [nope]\n")
    with pytest.raises(generate.SchemaError, match="not a list field"):
        _kinds(kinds=kinds)


def test_create_with_and_omit():
    (widget,) = _kinds()
    k = widget.kind_dict()
    assert k["create_with"] == [{"path": "widgets/key", "sets": ["token_ref", "public_key"]}]
    assert "public_key" not in widget.argument_spec() and "public_key" not in k["fields"]
    assert "public_key" not in k["required"]  # filled by create_with, so not asked for
    assert "token_ref" in k["secrets"]  # read-only secret: masked in output
    assert "update_secret" in widget.argument_spec()  # because api_key is a writable secret


def test_rename():
    (widget,) = _kinds()
    spec = widget.argument_spec()
    assert "widget_timeout" in spec and "timeout" not in spec
    assert widget.kind_dict()["options"] == {"timeout": "widget_timeout"}
    assert "timeout" in widget.kind_dict()["fields"]  # the field keeps Testudo's name
    assert widget.docs["widget_timeout"]["description"][-1] == "Testudo calls this field C(timeout)."


def test_write_only_and_personal():
    (widget,) = _kinds()
    k = widget.kind_dict()
    assert k["write_only"] == {"option": "passphrase", "path": "widgets/{id}/passphrase", "field": "passphrase",
                               "method": "POST"}
    assert widget.argument_spec()["passphrase"] == {"type": "str", "no_log": True}
    assert "passphrase" not in k["fields"]
    assert k["personal"] == ["owner_email"]
    assert k["str_maps"] == ["labels"]  # additionalProperties: {type: string}; overrides[].values is free
    doc = widget.documentation()
    assert "C(POST /api/v1/widgets/{id}/passphrase)" in " ".join(doc["options"]["passphrase"]["description"])
    assert any("C(view.personal)" in line for line in doc["description"])


def test_create_with_steps_secret_and_fixed(tmp_path):
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("""kinds:
  widget:
    rename: {timeout: widget_timeout}
    fixed: [mode, url]
    create_with:
      - when: {mode: push}
        path: widgets/issue
        body: [url]
        sets: [token_ref]
      - when: {mode: pull}
        path: widgets/import
        sets: [token_ref]
        secret: {option: pull_key, field: key, description: The key to pull with., rotate: true}
""")
    (widget,) = _kinds(kinds=kinds)
    k = widget.kind_dict()
    assert k["create_with"] == [
        {"path": "widgets/issue", "sets": ["token_ref"], "when": {"mode": "push"}, "body": ["url"]},
        {"path": "widgets/import", "sets": ["token_ref"], "when": {"mode": "pull"},
         "secret": {"option": "pull_key", "field": "key", "rotate": True}},
    ]
    assert k["fixed"] == ["mode", "url"]
    assert widget.argument_spec()["pull_key"] == {"type": "str", "no_log": True}
    doc = widget.documentation()
    text = " ".join(doc["description"])
    assert "creates the object with O(mode=push), it first asks Testudo (C(POST /api/v1/widgets/issue))" in text
    assert "O(mode), O(url) cannot change once the object exists" in text
    assert doc["options"]["pull_key"]["description"][0] == "The key to pull with."
    assert "sends it again on every run" in " ".join(doc["options"]["pull_key"]["description"])
    assert "when it creates the object with O(mode=pull)" in " ".join(doc["options"]["pull_key"]["description"])


def test_info_only(tmp_path):
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("kinds:\n  widget:\n    rename: {timeout: widget_timeout}\n    info_only: true\n"
                     "    description: [Widgets are read-only here.]\n")
    (widget,) = _kinds(kinds=kinds)
    files = generate.outputs([widget], tmp_path / "modules", runtime=None)
    assert sorted(p.name for p in files) == ["widget_info.py"]
    doc = widget.info_documentation()
    assert "Widgets are read-only here." in doc["description"] and "seealso" not in doc
    runtime = tmp_path / "runtime.yml"
    runtime.write_text("---\nrequires_ansible: '>=2.16.0'\n")
    text = generate.runtime_yml([widget], runtime)
    assert "widget_info" in text and "- widget\n" not in text
    kinds.write_text("kinds:\n  widget:\n    rename: {timeout: widget_timeout}\n    info_only: true\n    fixed: [mode]\n")
    with pytest.raises(generate.SchemaError, match="info_only"):
        _kinds(kinds=kinds)


@pytest.mark.parametrize("conf,msg", [
    ("write_only: {option: pin, path: x, field: pin}", "write_only needs description"),
    ("write_only: {option: name, path: x, field: pin, description: d}", "option name is taken"),
    ("write_only: {option: state, path: x, field: pin, description: d}", "option state is taken"),
    ("write_only: {option: pin, path: x, field: pin, description: d, method: GET}", "must be POST or PUT"),
])
def test_write_only_refusals(tmp_path, conf, msg):
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("kinds:\n  widget:\n    rename: {timeout: widget_timeout}\n    %s\n" % conf)
    with pytest.raises(generate.SchemaError, match=msg):
        _kinds(kinds=kinds)


@pytest.mark.parametrize("conf,msg", [
    ("rename: {nope: x}", "nope in rename is not a field"),
    ("rename: {timeout: name}", "name is taken"),
    ("rename: {timeout: token}", "token is taken"),
    ("omit: [nope]", "nope is not a field"),
    ("create_with: {path: x, sets: [nope]}", "nope is not a field"),
    ("create_with: {sets: [name]}", "needs a path"),
    ("create_with: [{path: x, sets: [token_ref], when: {nope: 1}}]", "nope is not a field"),
    ("create_with: [{path: x, sets: [token_ref], secret: {option: name, field: k, description: d}}]", "option name is taken"),
    ("fixed: [nope]", "nope is not a field"),
])
def test_create_with_and_omit_refusals(tmp_path, conf, msg):
    kinds = tmp_path / "kinds.yaml"
    rename = "" if "rename" in conf else "    rename: {timeout: widget_timeout}\n"
    kinds.write_text("kinds:\n  widget:\n%s    %s\n" % (rename, conf))
    with pytest.raises(generate.SchemaError, match=msg):
        _kinds(kinds=kinds)


def test_scope_default_follows_x_scopes(tmp_path):
    (widget,) = _kinds()  # x-scopes: global, site
    assert widget.kind_dict()["default_scope"] == "global"
    assert "defaults to V(global)" in " ".join(widget.documentation()["options"]["scope"]["description"])

    def node_only(doc):
        doc["components"]["schemas"]["Widget"]["x-scopes"] = ["node"]
        doc["components"]["schemas"]["Widget"]["required"].remove("scope")

    (widget,) = _kinds(_with_schema(tmp_path, node_only))
    assert widget.kind_dict()["default_scope"] is None
    assert "scope" in widget.kind_dict()["required"]  # needed to create, even if the schema does not say
    doc = " ".join(widget.documentation()["options"]["scope"]["description"])
    assert "C(node:<id>)" in doc and "there is no default" in doc


def test_markup_in_schema_text_is_escaped():
    (widget,) = _kinds()
    assert widget.docs["description"]["description"] == ["Description.", "Free text: shown as C (text) in the console."]


def _with_schema(tmp_path, change):
    doc = json.loads((FIXTURE / "openapi.json").read_text())
    change(doc)
    path = tmp_path / "openapi.json"
    path.write_text(json.dumps(doc))
    return path


def test_reserved_option_name_without_rename_is_refused(tmp_path):
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("kinds:\n  widget: {}\n")
    with pytest.raises(generate.SchemaError, match="add rename"):
        _kinds(kinds=kinds)


def test_reserved_option_name_is_refused(tmp_path):
    def add_state(doc):
        doc["components"]["schemas"]["Widget"]["properties"]["state"] = {"type": "string"}

    with pytest.raises(generate.SchemaError, match="widget.state collides with a module option"):
        _kinds(_with_schema(tmp_path, add_state))


def test_unknown_type_is_refused(tmp_path):
    def add_tuple(doc):
        doc["components"]["schemas"]["Widget"]["properties"]["odd"] = {"type": "tuple"}

    with pytest.raises(generate.SchemaError, match="unsupported type"):
        _kinds(_with_schema(tmp_path, add_tuple))


def test_unknown_kind_in_kinds_yaml(tmp_path):
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("kinds:\n  sprocket: {}\n")
    with pytest.raises(generate.SchemaError, match="sprocket"):
        _kinds(kinds=kinds)


def test_check_reports_a_stale_file(tmp_path, capsys):
    args = ["--schema", str(FIXTURE / "openapi.json"), "--kinds", str(FIXTURE / "kinds.yaml"), "--out", str(tmp_path),
            "--runtime", ""]
    assert generate.main(args) == 0
    assert generate.main(args + ["--check"]) == 0
    (tmp_path / "widget.py").write_text("# hand edit\n")
    assert generate.main(args + ["--check"]) == 1
    assert "differ" in capsys.readouterr().err


def test_committed_modules_are_current():
    """The modules in plugins/modules match the generator run on api/openapi.json."""
    assert generate.main(["--check"]) == 0


def test_action_group_lists_every_module(tmp_path):
    runtime = tmp_path / "runtime.yml"
    runtime.write_text("---\nrequires_ansible: '>=2.16.0'\n")
    text = generate.runtime_yml(_kinds(), runtime)
    assert text == ("---\nrequires_ansible: '>=2.16.0'\naction_groups:\n  testudo:\n"
                    "    - apply\n    - changeset\n    - widget\n    - widget_info\n")


def test_generation_is_deterministic():
    one = generate.outputs(_kinds(), Path("x"))
    two = generate.outputs(_kinds(), Path("x"))
    assert one == two
    assert copy.deepcopy(one) == one
