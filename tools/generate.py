#!/usr/bin/env python
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Generate plugins/modules/<kind>.py and <kind>_info.py from api/openapi.json.

Dev tool, not part of the built collection. Needs PyYAML.

    tools/generate.py            write the modules of the kinds in tools/kinds.yaml
    tools/generate.py --check    fail when the committed modules differ from a fresh run

How the schema maps (see tools/schema_inventory.py for what the schema uses):

- readOnly fields are no options; they are returned in RV(object).
- type, enum, items and properties give type, choices, elements and suboptions.
  Objects with additionalProperties (maps such as labels) are dicts compared whole.
- The schema's required list is checked when an object is created; updates may
  name only the fields they change. Required fields of nested objects are
  required suboptions.
- x-secret: no_log, masked in output, compared only with update_secret=always.
- x-ref: the option takes IDs or names; names are resolved through the kinds named.
- x-required-if: required_if; x-required-with: required_by;
  x-excluded-with: mutually_exclusive. x-required-without and the value
  constraints (pattern, minLength, maximum, maxItems, not/const, x-rule ...) are
  left to the server, which answers 422 with the field that is wrong.
- title, description, x-unit, x-datetime, format, x-sensitive: documentation.
- x-kind names the module; the list path comes from the OpenAPI paths.
  x-menu, x-role and x-scopes are not used.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
API = "/api/v1/"

# Options every <kind> module has besides the object's fields, and the
# connection options; a field with one of these names cannot be an option.
RESERVED = {"state", "id", "changeset", "update_secret", "endpoint", "token", "validate_certs", "ca_path", "timeout"}
# validate-modules wants no_log decided for options with such names.
NO_LOG_HINT = re.compile(r"(pass|key|token|secret|cred|private)", re.I)
MARKUP = re.compile(r"\b(RV|[IBCMULEVOP])\(")

FORMAT_DOC = {
    "date-time": "An RFC 3339 time such as V(2026-12-01T00:00:00Z).",
    "uri": "A URL.",
    "uuid": "A UUID.",
}


class SchemaError(Exception):
    pass


def kinds_text(x_ref):
    """ "alias|host|host_group" -> "alias, host or host_group" """
    kinds = x_ref.split("|")
    return kinds[0] if len(kinds) == 1 else ", ".join(kinds[:-1]) + " or " + kinds[-1]


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def sentence(text):
    text = " ".join((text or "").split())
    text = MARKUP.sub(lambda m: m.group(1) + " (", text)  # plain text, not Ansible markup
    if text and text[-1] not in ".!?":
        text += "."
    return text[:1].upper() + text[1:]


def own_sentence(text):
    """Our own text from kinds.yaml: Ansible markup such as O(source=local) is kept."""
    text = " ".join((text or "").split())
    if text and text[-1] not in ".!?":
        text += "."
    return text[:1].upper() + text[1:]


class Kind:
    """One x-kind of the schema, turned into options, docs and a KIND dict."""

    def __init__(self, doc, schema_name, conf, source):
        self.doc = doc
        self.doc_schemas = doc["components"]["schemas"]
        self.schema = doc["components"]["schemas"][schema_name]
        self.kind = self.schema["x-kind"]
        self.conf = conf or {}
        self.source = source
        self.path = list_path(doc, schema_name)
        self.read_only = []
        self.secrets = []
        self.maps = []
        self.str_maps = []  # maps whose values are strings (additionalProperties: {type: string})
        self.refs = {}
        self.excludes = {}
        self.unmapped = []
        props = self.schema.get("properties", {})
        self.matches = list(self.conf.get("matches", []))
        for name in self.matches:
            items = props.get(name, {}).get("items", {}) if props.get(name, {}).get("type") == "array" else None
            if items is None:
                raise SchemaError("kinds.yaml: %s.%s in matches is not a list field" % (self.kind, name))
            if items.get("type") != "string" or not items.get("x-ref"):
                raise SchemaError("kinds.yaml: %s.%s in matches: the schema no longer describes reference strings "
                                  "(noahzmr/testudo#39 fixed?); drop the override" % (self.kind, name))
        if "name" not in props:
            raise SchemaError("%s has no name field; identification by name is not possible" % self.kind)
        # kinds.yaml rename: {field: option} for fields named like a module option.
        self.rename = dict(self.conf.get("rename", {}))
        for name, option in self.rename.items():
            if name not in props:
                raise SchemaError("kinds.yaml: %s.%s in rename is not a field" % (self.kind, name))
            if option in RESERVED or option in props:
                raise SchemaError("kinds.yaml: %s rename %s: %s is taken" % (self.kind, name, option))
        for name, prop in sorted(props.items()):
            if prop.get("readOnly"):
                self.read_only.append(name)
            elif name in RESERVED and name not in self.rename:
                raise SchemaError("%s.%s collides with a module option; add rename: {%s: <option>} to kinds.yaml"
                                  % (self.kind, name, name))
        # kinds.yaml omit: writable fields that are no options (filled by create_with, say).
        self.omit = list(self.conf.get("omit", []))
        # kinds.yaml create_with: endpoints whose answer fills fields of a new object, such as
        # the key pair Testudo makes for a WireGuard tunnel. One step, or a list of steps with
        # a condition each (when: {field: value}); the first step that matches is taken. A
        # step may send fields of the object (body) and a secret option of its own.
        cw = self.conf.get("create_with")
        self.create_with = [cw] if isinstance(cw, dict) else list(cw or [])
        names = list(self.omit)
        for step in self.create_with:
            if not step.get("path"):
                raise SchemaError("kinds.yaml: %s create_with needs a path" % self.kind)
            names += list(step.get("sets", [])) + list(step.get("body", [])) + list(step.get("when", {}))
            secret = step.get("secret")
            if secret:
                for key in ("option", "field", "description"):
                    if not secret.get(key):
                        raise SchemaError("kinds.yaml: %s create_with secret needs %s" % (self.kind, key))
                if secret["option"] in RESERVED or secret["option"] in props:
                    raise SchemaError("kinds.yaml: %s create_with secret option %s is taken"
                                      % (self.kind, secret["option"]))
        # kinds.yaml fixed: fields that cannot change once the object exists.
        self.fixed = list(self.conf.get("fixed", []))
        for name in names + self.fixed:
            if name not in props:
                raise SchemaError("kinds.yaml: %s.%s is not a field" % (self.kind, name))
        filled = set(f for step in self.create_with for f in step.get("sets", []))
        # kinds.yaml write_only: a value Testudo takes through an endpoint of its own and never
        # returns, such as a local user's password. It becomes an option of its own.
        self.write_only = self.conf.get("write_only")
        if self.write_only:
            for key in ("option", "path", "field", "description"):
                if not self.write_only.get(key):
                    raise SchemaError("kinds.yaml: %s write_only needs %s" % (self.kind, key))
            if self.write_only["option"] in RESERVED or self.write_only["option"] in props:
                raise SchemaError("kinds.yaml: %s write_only option %s is taken" % (self.kind, self.write_only["option"]))
            self.write_only.setdefault("method", "POST")
            if self.write_only["method"] not in ("POST", "PUT"):
                raise SchemaError("kinds.yaml: %s write_only method must be POST or PUT" % self.kind)
        # kinds.yaml info_only: only the <kind>_info module, for kinds a wrong write would hurt
        # (who belongs to the cluster, who takes over).
        self.info_only = bool(self.conf.get("info_only"))
        if self.info_only and (self.create_with or self.write_only or self.fixed):
            raise SchemaError("kinds.yaml: %s is info_only; create_with, write_only and fixed do not apply"
                              % self.kind)
        # x-sensitive: personal fields, which Testudo leaves out for callers without view.personal.
        self.personal = sorted(n for n, p in props.items() if p.get("x-sensitive") == "personal")
        self.fields = sorted(n for n, p in props.items() if not p.get("readOnly") and n not in self.omit)
        self.required = sorted(n for n in self.schema.get("required", []) if n in self.fields and n not in filled)
        # x-scopes: the levels an object of the kind may be scoped to. Without global there is
        # no default scope, and creating the object needs one.
        self.scopes = list(self.schema.get("x-scopes") or ["global", "site", "node"])
        self.default_scope = "global" if "global" in self.scopes else None
        if self.default_scope is None and "scope" in self.fields and "scope" not in self.required:
            self.required = sorted(self.required + ["scope"])
        # Read-only secrets (references into the node's secret store) are masked in output too.
        self.masked = sorted(n for n, p in props.items() if p.get("readOnly") and p.get("x-secret"))
        self.options, self.docs, self.constraints = self.walk(self.schema, "")

    # --- schema walk ------------------------------------------------------------

    def walk(self, obj, prefix):
        """(argument_spec, option docs, constraints) for the writable properties of obj."""
        props = obj.get("properties", {})
        required = set(obj.get("required", [])) if prefix else set()
        spec, docs = {}, {}
        for name in sorted(props):
            prop = props[name]
            if prop.get("readOnly") or (not prefix and name in self.omit):
                continue
            path = prefix + name
            opt, doc = self.option(prop, path)
            if name in required:
                opt["required"] = True
                doc["required"] = True
                doc = {key: doc[key] for key in ("description", "type", "elements", "choices", "required", "suboptions")
                       if key in doc}
            spec[name] = opt
            docs[name] = doc
        constraints = self.constraints_of(props, prefix)
        self.document_constraints(props, prefix, docs)
        if not prefix and self.rename:
            spec, docs, constraints = self.renamed(spec, docs, constraints)
        return spec, docs, constraints

    def renamed(self, spec, docs, constraints):
        """Options for the fields in kinds.yaml rename get their new names, also in constraints."""
        def new(name):
            return self.rename.get(name, name)

        for field in self.rename:
            if field in docs:
                docs[field]["description"].append("Testudo calls this field C(%s)." % field)
        spec = {new(k): v for k, v in spec.items()}
        docs = {new(k): v for k, v in docs.items()}
        out = {}
        for key, value in constraints.items():
            if key == "required_if":
                out[key] = [[new(a), b, [new(c) for c in cs]] for a, b, cs in value]
            elif key == "required_by":
                out[key] = {new(k): [new(c) for c in v] for k, v in value.items()}
            else:
                out[key] = [[new(c) for c in group] for group in value]
        return spec, docs, out

    def document_constraints(self, props, prefix, docs):
        by_norm = {norm(n): n for n, p in props.items() if not p.get("readOnly")}

        def ref(go_name):
            other = by_norm.get(norm(go_name))
            return other and "O(%s%s)" % (prefix, other)

        for name in sorted(docs):
            prop, lines = props[name], docs[name]["description"]
            if "x-required-if" in prop:
                go_field, dummy, value = prop["x-required-if"].partition(" ")
                other = by_norm.get(norm(go_field))
                if other:
                    lines.append("Required when O(%s%s=%s)." % (prefix, other, value))
            if ref(prop.get("x-required-with", "")):
                lines.append("Required when %s is given." % ref(prop["x-required-with"]))
            if ref(prop.get("x-required-without", "")):
                lines.append("Required when %s is not given." % ref(prop["x-required-without"]))
            if ref(prop.get("x-excluded-with", "")):
                lines.append("Cannot be given together with %s; giving this option clears it on the object."
                             % ref(prop["x-excluded-with"]))
        # the other side of each exclusion
        for name in sorted(docs):
            for other in sorted(props):
                if other in docs and norm(props[other].get("x-excluded-with", "")) == norm(name):
                    docs[name]["description"].append(
                        "Cannot be given together with O(%s%s); giving this option clears it on the object."
                        % (prefix, other))

    def option(self, prop, path):
        if path in self.matches:
            return self.match_option(prop, path)
        t = prop.get("type")
        opt, doc = {}, {"description": self.describe(prop, path)}
        if prop.get("x-secret"):
            self.secrets.append(path)
            opt["no_log"] = True
        elif NO_LOG_HINT.search(path.rsplit(".", 1)[-1]):
            opt["no_log"] = False
        if prop.get("x-ref"):
            self.ref(prop, path)

        if t == "array":
            items = prop.get("items", {})
            opt["type"] = "list"
            if items.get("x-ref"):
                self.ref(items, path + "[]")
            if items.get("x-secret"):
                self.secrets.append(path + "[]")
                opt["no_log"] = True
            if items.get("type") == "object" and items.get("properties"):
                opt["elements"] = "dict"
                opt["options"], doc["suboptions"], cons = self.walk(items, path + "[].")
                opt.update(cons)
            else:
                opt["elements"] = scalar(items.get("type"), path)
                if items.get("enum"):
                    opt["choices"] = list(items["enum"])
        elif t == "object":
            opt["type"] = "dict"
            if prop.get("properties"):
                opt["options"], doc["suboptions"], cons = self.walk(prop, path + ".")
                opt.update(cons)
            else:
                self.maps.append(path)
                if (prop.get("additionalProperties") or {}).get("type") == "string":
                    self.str_maps.append(path)
        else:
            opt["type"] = scalar(t, path)
            if prop.get("enum"):
                opt["choices"] = list(prop["enum"])

        for key in ("type", "elements", "choices"):
            if key in opt:
                doc[key] = opt[key]
        if doc.get("suboptions") == {}:
            del doc["suboptions"]
            del opt["options"]
        order = ("description", "type", "elements", "choices", "required", "suboptions")
        return opt, {key: doc[key] for key in order if key in doc}

    def match_option(self, prop, path):
        """A Testudo Match list: terms of {ref, literal, negate} (kinds.yaml matches, noahzmr/testudo#39)."""
        items = prop["items"]
        self.ref(items, path + "[].ref")
        lines = [sentence(prop.get("title") or path)]
        if prop.get("description"):
            lines.append(sentence(prop["description"]))
        lines.append("Each term names an object with O(%s[].ref) or gives a value with O(%s[].literal)." % (path, path))
        options = dict(
            ref=dict(type="str"),
            literal=dict(type="str"),
            negate=dict(type="bool"),
        )
        opt = dict(type="list", elements="dict", options=options,
                   mutually_exclusive=[["literal", "ref"]], required_one_of=[["literal", "ref"]])
        doc = dict(description=lines, type="list", elements="dict", suboptions=dict(
            literal=dict(description=["A value typed into the term instead of an object, such as an address, a "
                                      "network or a port range."], type="str"),
            negate=dict(description=["Matches everything but this term."], type="bool"),
            ref=dict(description=["The ID or the name of an object of kind %s." % kinds_text(items["x-ref"])],
                     type="str"),
        ))
        return opt, doc

    def ref(self, node, path):
        kinds = []
        for k in node["x-ref"].split("|"):
            kinds.append([k, self.path_of(k)])
        ref = {"kinds": kinds}
        if node.get("pattern"):
            ref["keep"] = node["pattern"]
        self.refs[path] = ref

    def path_of(self, kind):
        for name, schema in self.doc_schemas.items():
            if schema.get("x-kind") == kind:
                return list_path(self.doc, name)
        raise SchemaError("x-ref names unknown kind %s" % kind)

    def describe(self, prop, path):
        lines = []
        title, desc = prop.get("title"), prop.get("description")
        if title:
            lines.append(sentence(title))
        if desc and sentence(desc) not in lines:
            lines.append(sentence(desc))
        items = prop.get("items", {}) if prop.get("type") == "array" else {}
        ref = prop.get("x-ref") or items.get("x-ref")
        if ref:
            if items:
                lines.append("Takes the IDs or names of objects of kind %s." % kinds_text(ref))
            else:
                lines.append("Takes the ID or the name of an object of kind %s." % kinds_text(ref))
        fmt = prop.get("format") or items.get("format")
        if fmt in FORMAT_DOC and not ref:
            lines.append(FORMAT_DOC[fmt])
        if prop.get("x-datetime"):
            lines.append("A time of day as HH:MM.")
        if prop.get("x-unit"):
            lines.append("Unit: %s." % prop["x-unit"])
        if prop.get("x-secret"):
            lines.append("Testudo returns it masked. It is only sent when the object is created, "
                         "unless O(update_secret=always).")
        if prop.get("x-sensitive") == "personal":
            lines.append("Personal data: left out of answers to callers without the permission to view it.")
        return lines

    def constraints_of(self, props, prefix):
        """x-required-if/with and x-excluded-with as argument_spec constraints."""
        by_norm = {norm(n): n for n, p in props.items() if not p.get("readOnly")}
        required_if, required_by, exclusive = {}, {}, []
        for name in sorted(props):
            prop = props[name]
            if prop.get("readOnly"):
                continue
            if "x-required-if" in prop:
                go_field, dummy, value = prop["x-required-if"].partition(" ")
                other = by_norm.get(norm(go_field))
                if other is None:
                    self.unmapped.append("%s%s x-required-if %s" % (prefix, name, prop["x-required-if"]))
                    continue
                value = typed(props[other], value)
                required_if.setdefault((other, value), []).append(name)
            if "x-required-with" in prop:
                other = by_norm.get(norm(prop["x-required-with"]))
                if other is None:
                    self.unmapped.append("%s%s x-required-with %s" % (prefix, name, prop["x-required-with"]))
                    continue
                required_by.setdefault(other, []).append(name)
            if "x-excluded-with" in prop:
                other = by_norm.get(norm(prop["x-excluded-with"]))
                if other is None:
                    self.unmapped.append("%s%s x-excluded-with %s" % (prefix, name, prop["x-excluded-with"]))
                    continue
                exclusive.append(sorted([name, other]))
                if not prefix:
                    # Giving one side clears the other, which the stored object may still hold.
                    self.excludes.setdefault(name, []).append([other, ZERO.get(props[other].get("type"))])
                    self.excludes.setdefault(other, []).append([name, ZERO.get(prop.get("type"))])
            if "x-required-without" in prop:
                self.unmapped.append("%s%s x-required-without %s (left to the server)"
                                     % (prefix, name, prop["x-required-without"]))
        out = {}
        if required_if:
            out["required_if"] = [[k[0], k[1], sorted(v)] for k, v in sorted(required_if.items(), key=str)]
        if required_by:
            out["required_by"] = {k: sorted(v) for k, v in sorted(required_by.items())}
        if exclusive:
            out["mutually_exclusive"] = sorted(exclusive)
        return out

    # --- output ---------------------------------------------------------------

    @property
    def plural(self):
        return self.path.replace("-", " ")

    def kind_dict(self):
        out = dict(
            kind=self.kind,
            path=self.path,
            fields=self.fields,
            required=self.required,
            read_only=self.read_only,
            secrets=sorted(self.secrets + self.masked),
            maps=sorted(self.maps),
            refs={k: self.refs[k] for k in sorted(self.refs)},
            excludes={k: sorted(v) for k, v in sorted(self.excludes.items())},
            create_with=self._create_with() or None,
            options={k: self.rename[k] for k in sorted(self.rename)},
            default_scope=self.default_scope,
        )
        if self.fixed:
            out["fixed"] = list(self.fixed)
        if self.str_maps:
            out["str_maps"] = sorted(self.str_maps)
        if self.write_only:
            out["write_only"] = {k: self.write_only[k] for k in ("option", "path", "field", "method")}
        if self.personal:
            out["personal"] = self.personal
        return out

    def _create_with(self):
        out = []
        for step in self.create_with:
            s = dict(path=step["path"], sets=list(step.get("sets", [])))
            if step.get("when"):
                s["when"] = dict(step["when"])
            if step.get("body"):
                s["body"] = list(step["body"])
            if step.get("secret"):
                s["secret"] = dict(option=step["secret"]["option"], field=step["secret"]["field"])
                if step["secret"].get("rotate"):
                    s["secret"]["rotate"] = True
            out.append(s)
        return out

    def _rotates(self):
        return any((step.get("secret") or {}).get("rotate") for step in self.create_with)

    @staticmethod
    def _when(step):
        return " with %s" % " and ".join("O(%s=%s)" % kv for kv in sorted(step["when"].items())) if step.get("when") else ""

    def argument_spec(self):
        spec = dict(self.options)
        spec["state"] = dict(type="str", choices=["present", "absent"], default="present")
        spec["id"] = dict(type="str")
        spec["changeset"] = dict(type="str")
        if self.write_only:
            spec[self.write_only["option"]] = dict(type="str", no_log=True)
        for step in self.create_with:
            if step.get("secret"):
                spec[step["secret"]["option"]] = dict(type="str", no_log=True)
        if self.secrets or self.write_only or self._rotates():
            spec["update_secret"] = dict(type="str", choices=["always", "on_create"], default="on_create")
        return spec

    def documentation(self):
        title = self.conf.get("title") or self.plural
        description = [
            "Creates, updates or deletes %s in Testudo." % title,
            "The object is identified by O(id), or by O(name) within O(scope)." if "scope" in self.fields
            else "The object is identified by O(id) or by O(name).",
            "Without O(changeset), each change is applied and confirmed at once. With O(changeset), it is only "
            "recorded in the change set and applied later by M(dateo.testudo.apply).",
        ] + [" ".join(x.split()) for x in self.conf.get("description", [])]  # our own text: markup allowed
        if self.personal:
            description.append(
                "Testudo leaves the personal fields (%s) out of its answers to a token without the C(view.personal) "
                "permission on %s. The module then can neither compare nor keep them, so it fails instead of "
                "changing such an object." % (", ".join("C(%s)" % f for f in self.personal), title))
        if self.required:
            description.append("Creating the object needs %s." % ", ".join("O(%s)" % r for r in self.required))
        for step in self.create_with:
            description.append(
                "When the module creates the object%s, it first asks Testudo (C(POST /api/v1/%s)) for %s, which "
                "Testudo makes and keeps; RV(object) returns them, secrets masked. In check mode nothing is asked for."
                % (self._when(step), step["path"], ", ".join("C(%s)" % f for f in step["sets"])))
        if self.fixed:
            description.append(
                "%s cannot change once the object exists; the module fails rather than change them. Create a new "
                "object (another O(name)) instead." % ", ".join("O(%s)" % f for f in self.fixed))
        options = dict(self.docs)
        options["state"] = dict(description=["Whether the object should exist."], type="str",
                                choices=["present", "absent"], default="present")
        options["id"] = dict(description=["ID of the object.",
                                          "When the object is created, it gets this ID; without it, the module "
                                          "picks a random UUID."],
                             type="str")
        options["changeset"] = dict(description=["ID of a change set (see M(dateo.testudo.changeset)) to record "
                                                 "the change in instead of applying it.",
                                                 "Objects created in a change set can be referenced by the ID this "
                                                 "module returns, but not by name, before the change set is applied."],
                                    type="str")
        for step in self.create_with:
            if step.get("secret"):
                options[step["secret"]["option"]] = dict(
                    description=[own_sentence(x) for x in _lines(step["secret"]["description"])] + [
                        "Testudo never returns it. The module sends it (C(POST /api/v1/%s)) when it creates "
                        "the object%s, and needs it then." % (step["path"], self._when(step))]
                    + (["With O(update_secret=always), the module sends it again on every run and the object gets "
                        "the new %s; the task then always reports a change." % ", ".join("C(%s)" % f for f in step["sets"])]
                       if step["secret"].get("rotate") else
                       ["Later runs do not send it again."]),
                    type="str")
        if self.write_only:
            options[self.write_only["option"]] = dict(
                description=[own_sentence(x) for x in _lines(self.write_only["description"])] + [
                    "Testudo never returns it. The module sets it (C(%s /api/v1/%s)) after it creates the "
                    "object, and on later runs only with O(update_secret=always)."
                    % (self.write_only["method"], self.write_only["path"]),
                    "Cannot be combined with O(changeset)."],
                type="str")
        if self.secrets or self.write_only or self._rotates():
            options["update_secret"] = dict(
                description=["V(on_create) sends secret fields only when the object is created, and never reports "
                             "them as changed.",
                             "V(always) sends them on every run, so the task always reports a change."],
                type="str", choices=["always", "on_create"], default="on_create")
        if "name" in options:
            options["name"]["description"] = options["name"]["description"] + [
                "Identifies the object when O(id) is not given."]
        if "scope" in options:
            levels = {"global": "V(global)", "site": "C(site:<id>)", "node": "C(node:<id>)"}
            lines = ["Testudo allows %s for %s." % (" or ".join(levels.get(s, s) for s in self.scopes), title),
                     "When identifying the object by O(name), limits the search to this scope."]
            if self.default_scope:
                lines.append("When the object is created, defaults to V(%s)." % self.default_scope)
            else:
                lines.append("Needed to create the object; there is no default.")
            options["scope"]["description"] = options["scope"]["description"] + lines
        doc = dict(
            module=self.kind,
            short_description="Manage Testudo %s" % title,
            version_added=self.conf.get("version_added", "0.1.0"),
            description=description,
            author=["dateo (@dateo)"],
            extends_documentation_fragment=["dateo.testudo.connection"],
            options={k: options[k] for k in sorted(options)},
            attributes=dict(
                check_mode=dict(description="Can run in check_mode and return changed status prediction without "
                                            "modifying target.", support="full"),
                diff_mode=dict(description="Will return details on what has changed (or possibly needs changing in "
                                           "check_mode), when in diff mode.", support="full"),
            ),
            notes=["Generated from Testudo's OpenAPI document (%s)." % self.source],
            seealso=[dict(module="dateo.testudo.%s_info" % self.kind), dict(module="dateo.testudo.apply")],
        )
        return doc

    def return_fields(self):
        out = {}
        for name, prop in sorted(self.schema.get("properties", {}).items()):
            t = prop.get("type")
            entry = dict(description=sentence(prop.get("title") or name), type=RETURN_TYPES.get(t, "raw"),
                         returned="when set")
            if t == "array":
                entry["elements"] = "dict" if name in self.matches else RETURN_TYPES.get(
                    prop.get("items", {}).get("type"), "raw")
            out[name] = entry
        return out

    def returns(self):
        ret = dict(
            object=dict(description=["The object as Testudo stores it, with secrets masked.",
                                     "In check mode, and with O(changeset), the object as it would be stored."],
                        returned="when the object exists or is created", type="dict",
                        contains=self.return_fields()),
            changeset=dict(description="The change set the change was recorded in.",
                           returned="with O(changeset), when something changed", type="dict",
                           contains=dict(id=dict(description="ID of the change set.", type="str"),
                                         version=dict(description="Version of the change set.", type="int"),
                                         ops=dict(description="Number of objects the change set changes.",
                                                  type="int"))),
            apply=dict(description="How the change was applied and confirmed.",
                       returned="without O(changeset), when something changed", type="dict",
                       contains=dict(index=dict(description="Index of the change in Testudo's history.", type="int",
                                                returned="when the change waited for confirmation"),
                                     confirmed=dict(description="Whether the change was confirmed.", type="bool",
                                                    returned="when the change waited for confirmation"),
                                     applied_directly=dict(description="The change altered nothing running, so it "
                                                                       "needed no confirmation.",
                                                           type="bool", returned="when true"))),
        )
        return ret

    def examples(self):
        if self.conf.get("examples"):
            return self.conf["examples"].strip() + "\n"
        lines = ["- name: Ensure the %s exists" % self.kind, "  dateo.testudo.%s:" % self.kind, "    name: example"]
        lines += ["- name: Remove it", "  dateo.testudo.%s:" % self.kind, "    name: example", "    state: absent"]
        return "\n".join(lines) + "\n"

    # info module -------------------------------------------------------------

    def info_documentation(self):
        title = self.conf.get("title") or self.plural
        return dict(
            module="%s_info" % self.kind,
            short_description="List Testudo %s" % title,
            version_added=self.conf.get("version_added", "0.1.0"),
            description=["Returns %s from Testudo, all of them or those that match." % title]
            + ([" ".join(x.split()) for x in self.conf.get("description", [])] if self.info_only else []),
            author=["dateo (@dateo)"],
            extends_documentation_fragment=["dateo.testudo.connection"],
            options=dict(
                id=dict(description=["Return only the object with this ID."], type="str"),
                limit=dict(description=["Return at most this many objects (Testudo caps it at 10000)."], type="int"),
                name=dict(description=["Return only the objects with this name."], type="str"),
                q=dict(description=["Search terms, as in the table of the Testudo console."], type="str"),
                sort=dict(description=["Field to sort by; a leading C(-) sorts in descending order."], type="str"),
            ),
            attributes=dict(
                check_mode=dict(description="Can run in check_mode and return changed status prediction without "
                                            "modifying target.", support="full"),
            ),
            notes=["Generated from Testudo's OpenAPI document (%s)." % self.source],
            **({} if self.info_only else dict(seealso=[dict(module="dateo.testudo.%s" % self.kind)]))
        )

    def info_returns(self):
        return dict(objects=dict(description="The objects found, with secrets masked.", returned="always",
                                 type="list", elements="dict", contains=self.return_fields()))

    def info_examples(self):
        return "\n".join([
            "- name: List all %s" % self.plural,
            "  dateo.testudo.%s_info:" % self.kind,
            "  register: all_%s" % self.kind,
            "",
            "- name: Find one by name",
            "  dateo.testudo.%s_info:" % self.kind,
            "    name: example",
            "  register: found",
        ]) + "\n"


# What clears a field of each type.
ZERO = {"string": "", "array": [], "object": {}, "boolean": False, "integer": 0, "number": 0}

RETURN_TYPES = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "array": "list",
                "object": "dict"}


def _lines(text):
    """A kinds.yaml description: one string or a list of them."""
    return [text] if isinstance(text, str) else list(text)


def scalar(t, path):
    types = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", None: "raw"}
    if t not in types:
        raise SchemaError("%s: unsupported type %r" % (path, t))
    return types[t]


def typed(prop, value):
    if prop.get("type") == "boolean":
        return value == "true"
    if prop.get("type") == "integer":
        return int(value)
    return value


def list_path(doc, schema_name):
    ref = "#/components/schemas/" + schema_name
    for path, ops in sorted(doc["paths"].items()):
        get = ops.get("get") if isinstance(ops, dict) else None
        if not get or "{" in path or not path.startswith(API):
            continue
        schema = get.get("responses", {}).get("200", {}).get("content", {}).get("application/json", {}).get("schema", {})
        if schema.get("type") == "array" and schema.get("items", {}).get("$ref") == ref:
            return path[len(API):]
    raise SchemaError("no list path for %s" % schema_name)


# --- rendering ---------------------------------------------------------------


class _Dumper(yaml.SafeDumper):
    """Indents lists under their key, as yamllint expects."""

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


def dump(data):
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, default_flow_style=False, width=110, allow_unicode=True)


def literal(value, indent=0, width=110):
    """A Python literal of value, sorted, with PEP 8 hanging indents."""
    flat = _flat(value)
    if len(flat) + indent <= width or not isinstance(value, (dict, list)) or not value:
        return flat
    pad = " " * (indent + 4)
    if isinstance(value, dict):
        items = ["%s%r: %s," % (pad, k, literal(value[k], indent + 4, width)) for k in sorted(value)]
        return "{\n%s\n%s}" % ("\n".join(items), " " * indent)
    items = ["%s%s," % (pad, literal(v, indent + 4, width)) for v in value]
    return "[\n%s\n%s]" % ("\n".join(items), " " * indent)


def _flat(value):
    if isinstance(value, dict):
        return "{%s}" % ", ".join("%r: %s" % (k, _flat(value[k])) for k in sorted(value))
    if isinstance(value, list):
        return "[%s]" % ", ".join(_flat(v) for v in value)
    return repr(value)


HEADER = """#!/usr/bin/python
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

# Generated by tools/generate.py from api/openapi.json ({source}).
# Do not edit: change the generator or tools/kinds.yaml and run tools/generate.py.

from __future__ import annotations

DOCUMENTATION = r\"\"\"
{doc}\"\"\"

EXAMPLES = r\"\"\"
{examples}\"\"\"

RETURN = r\"\"\"
{ret}\"\"\"
"""


def render_kind(k):
    constraints = {key: k.constraints[key] for key in sorted(k.constraints)}
    kwargs = "".join(", %s=%s" % (key, key.upper()) for key in constraints)
    consts = "".join("\n%s = %s\n" % (key.upper(), literal(value)) for key, value in constraints.items())
    return (HEADER.format(source=k.source, doc=dump(k.documentation()), examples=k.examples(), ret=dump(k.returns()))
            + "\nfrom ansible_collections.dateo.testudo.plugins.module_utils.kind import main_kind\n"
            + "\nKIND = %s\n" % literal(k.kind_dict())
            + "\nARGUMENT_SPEC = %s\n" % literal(k.argument_spec())
            + consts
            + "\n\ndef main():\n    main_kind(KIND, ARGUMENT_SPEC%s)\n" % kwargs
            + '\n\nif __name__ == "__main__":\n    main()\n')


def render_info(k):
    spec = dict(id=dict(type="str"), name=dict(type="str"), q=dict(type="str"), sort=dict(type="str"),
                limit=dict(type="int"))
    return (HEADER.format(source=k.source, doc=dump(k.info_documentation()), examples=k.info_examples(),
                          ret=dump(k.info_returns()))
            + "\nfrom ansible_collections.dateo.testudo.plugins.module_utils.kind import main_info\n"
            + "\nKIND = %s\n" % literal(k.kind_dict())
            + "\nARGUMENT_SPEC = %s\n" % literal(spec)
            + "\n\ndef main():\n    main_info(KIND, ARGUMENT_SPEC)\n"
            + '\n\nif __name__ == "__main__":\n    main()\n')


def load(schema_path, kinds_path):
    doc = json.loads(Path(schema_path).read_text())
    conf = yaml.safe_load(Path(kinds_path).read_text()) or {}
    source_file = Path(schema_path).parent / "SOURCE"
    source = "schema"
    if source_file.exists():
        src = yaml.safe_load(source_file.read_text())
        source = "%s %s" % (src["repository"], str(src["commit"])[:12])
    by_kind = {s.get("x-kind"): name for name, s in doc["components"]["schemas"].items() if s.get("x-kind")}
    kinds = []
    for kind, kconf in sorted((conf.get("kinds") or {}).items()):
        if kind not in by_kind:
            raise SchemaError("kinds.yaml names %s, which the schema does not have" % kind)
        kinds.append(Kind(doc, by_kind[kind], kconf, source))
    return kinds


# Hand-written modules that belong to the action group too.
HAND_WRITTEN = ["apply", "changeset"]


def runtime_yml(kinds, path):
    """meta/runtime.yml with the action group listing every module."""
    runtime = yaml.safe_load(Path(path).read_text()) or {}
    modules = sorted(HAND_WRITTEN + [k.kind for k in kinds if not k.info_only] + ["%s_info" % k.kind for k in kinds])
    runtime["action_groups"] = {"testudo": modules}
    return "---\n" + dump(runtime)


def outputs(kinds, out_dir, runtime=None):
    files = {}
    for k in kinds:
        if not k.info_only:
            files[Path(out_dir) / ("%s.py" % k.kind)] = render_kind(k)
        files[Path(out_dir) / ("%s_info.py" % k.kind)] = render_info(k)
    if runtime:
        files[Path(runtime)] = runtime_yml(kinds, runtime)
    return files


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--schema", default=ROOT / "api" / "openapi.json")
    ap.add_argument("--kinds", default=ROOT / "tools" / "kinds.yaml")
    ap.add_argument("--out", default=ROOT / "plugins" / "modules")
    ap.add_argument("--runtime", default=ROOT / "meta" / "runtime.yml",
                    help="meta/runtime.yml to keep the action group in; '' to leave it alone")
    ap.add_argument("--check", action="store_true", help="fail if the files on disk differ")
    args = ap.parse_args(argv)

    try:
        kinds = load(args.schema, args.kinds)
    except SchemaError as e:
        print("generate: %s" % e, file=sys.stderr)
        return 2
    stale = 0
    for path, text in sorted(outputs(kinds, args.out, args.runtime or None).items()):
        old = path.read_text() if path.exists() else ""
        if old == text:
            continue
        if args.check:
            stale += 1
            sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), text.splitlines(True),
                                                       str(path), str(path) + " (generated)"))
        else:
            path.write_text(text)
            print("wrote %s" % path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    for k in kinds:
        for u in k.unmapped:
            print("note: %s: %s" % (k.kind, u), file=sys.stderr)
    if stale:
        print("generate: %d file(s) differ from tools/generate.py output; run tools/generate.py" % stale,
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
