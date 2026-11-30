# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Runtime of the generated dateo.testudo.<kind> and <kind>_info modules.

A generated module holds only its documentation, its argument_spec and a KIND
dict produced by tools/generate.py from api/openapi.json:

    KIND = dict(
        kind="filter_rule",                  # x-kind
        path="filter-rules",                 # list path below /api/v1
        fields=["action", ...],              # writable fields = module options
        required=["action", "name", ...],    # needed to create the object
        read_only=["id", "created_at", ...],
        secrets=["psk", "peers[].key"],      # x-secret
        maps=["labels"],                     # objects with additionalProperties
        refs={"from_zones[]": dict(kinds=[["zone", "zones"]], keep="^...$")},
    )
"""

from __future__ import annotations

import re
import uuid

from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoError
from ansible_collections.dateo.testudo.plugins.module_utils.module import run, testudo_module
from ansible_collections.dateo.testudo.plugins.module_utils.object import (
    ObjectSpec,
    compare,
    map_path,
    mask_secrets,
    prune,
)
from ansible_collections.dateo.testudo.plugins.module_utils.write import Writer

UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
DEFAULT_SCOPE = "global"

# Options of every <kind> module besides the object's own fields.
COMMON_OPTIONS = ("state", "id", "changeset", "update_secret")


def spec_of(kind):
    return ObjectSpec(read_only=kind["read_only"], secrets=kind["secrets"], maps=kind["maps"])


class Resolver:
    """Turns the names in reference fields (x-ref) into IDs."""

    def __init__(self, client):
        self.client = client
        self.cache = {}

    def _objects(self, path):
        if path not in self.cache:
            self.cache[path] = [o for o in self.client.list(path) if isinstance(o, dict)]
        return self.cache[path]

    def resolve(self, field, value, ref):
        if not isinstance(value, str) or UUID.match(value):
            return value
        keep = ref.get("keep")
        if keep and re.match(keep, value):
            return value  # a literal the field accepts as it is, such as this-firewall
        found = []
        for kind, path in ref["kinds"]:
            found.extend((kind, o["id"]) for o in self._objects(path) if o.get("name") == value)
        kinds = " or ".join(k for k, dummy in ref["kinds"])
        if not found:
            raise TestudoError("%s: no %s is named %r" % (field, kinds, value), code="unknown_reference")
        if len(found) > 1:
            raise TestudoError(
                "%s: %d objects are named %r (%s); use the ID"
                % (field, len(found), value, ", ".join("%s %s" % f for f in found)),
                code="ambiguous_reference",
            )
        return found[0][1]

    def resolve_all(self, desired, refs):
        for path, ref in sorted(refs.items()):
            field = path.split("[", 1)[0].split(".", 1)[0]
            if field in desired:
                desired = map_path(desired, path, lambda v, p=path, r=ref: self.resolve(p, v, r))
        return desired


def _plain_ref(value):
    """A reference the API answers as {"ref": id} (Testudo's Match), as the plain id.

    Testudo accepts an id string for such fields but answers with an object,
    which its OpenAPI document does not say. Entries with a literal or negate
    stay objects and are sent back as they are.
    """
    if isinstance(value, dict) and set(value) == {"ref"}:
        return value["ref"]
    return value


def normalize_refs(obj, refs):
    """obj with every reference field in plain-id form."""
    if not isinstance(obj, dict):
        return obj
    for path in sorted(refs):
        obj = map_path(obj, path, _plain_ref)
    return obj


def find(client, kind, obj_id=None, name=None, scope=None):
    """(object, version) of the object meant, or (None, None)."""
    path = kind["path"]
    if obj_id:
        obj, version = client.get(path, obj_id)
        return normalize_refs(obj, kind["refs"]), version
    matches = [o for o in client.list(path) if isinstance(o, dict) and o.get("name") == name]
    if scope:
        matches = [o for o in matches if o.get("scope", DEFAULT_SCOPE) == scope]
    if not matches:
        return None, None
    if len(matches) > 1:
        raise TestudoError(
            "%d %s objects are named %r (in scopes %s); give scope or id"
            % (len(matches), kind["kind"], name, ", ".join(sorted(str(o.get("scope")) for o in matches))),
            code="ambiguous_name",
        )
    obj, version = client.get(path, matches[0]["id"])
    return normalize_refs(obj, kind["refs"]), version


def _present(module, client, kind, current, version):
    p = module.params
    spec = spec_of(kind)
    desired = {f: p[f] for f in kind["fields"] if p.get(f) is not None}
    desired = Resolver(client).resolve_all(prune(desired), kind["refs"])

    if current is None:
        if "scope" in kind["fields"]:
            desired.setdefault("scope", DEFAULT_SCOPE)
        missing = [f for f in kind["required"] if f not in desired]
        if missing:
            module.fail_json(msg="to create the %s, also give: %s" % (kind["kind"], ", ".join(sorted(missing))))

    changed, payload, diff = compare(desired, current, spec, update_secret=p.get("update_secret") or "on_create")
    result = dict(changed=changed)
    if module._diff:
        result["diff"] = diff
    if not changed:
        result["object"] = mask_secrets(current, spec)
        module.exit_json(**result)

    writer = Writer(client, changeset=p.get("changeset"))
    if current is None:
        # A client-chosen ID, so that the object can be referenced before it exists
        # (in a change set) and the result names it in check mode too.
        payload["id"] = p.get("id") or str(uuid.uuid4())
        if module.check_mode:
            result["object"] = mask_secrets(payload, spec)
            module.exit_json(**result)
        r = writer.create(kind["path"], payload)
    else:
        if module.check_mode:
            result["object"] = mask_secrets(dict(payload, id=current["id"]), spec)
            module.exit_json(**result)
        r = writer.update(kind["path"], current["id"], payload, version)

    obj = r.object if r.object and r.changeset is None else dict(payload, id=payload.get("id") or current["id"])
    obj = normalize_refs(obj, kind["refs"])
    result["object"] = mask_secrets(obj, spec)
    result.update(r.result())
    module.exit_json(**result)


def _absent(module, client, kind, current, version):
    spec = spec_of(kind)
    if current is None:
        module.exit_json(changed=False)
    result = dict(changed=True, object=mask_secrets(current, spec))
    if module._diff:
        result["diff"] = dict(before=mask_secrets(current, spec), after={})
    if not module.check_mode:
        r = Writer(client, changeset=module.params.get("changeset")).delete(kind["path"], current["id"], version)
        result.update(r.result())
    module.exit_json(**result)


def main_kind(kind, argument_spec, **kwargs):
    """main() of a generated <kind> module."""
    module = testudo_module(argument_spec, supports_check_mode=True, **kwargs)
    p = module.params
    if not p.get("id") and not p.get("name"):
        module.fail_json(msg="give id or name to say which %s is meant" % kind["kind"])

    def body(module, client):
        current, version = find(client, kind, p.get("id"), p.get("name"), p.get("scope"))
        if p["state"] == "absent":
            _absent(module, client, kind, current, version)
        else:
            _present(module, client, kind, current, version)

    run(module, body)


def main_info(kind, argument_spec):
    """main() of a generated <kind>_info module."""
    module = testudo_module(argument_spec, supports_check_mode=True, mutually_exclusive=[("id", "name", "q")])
    p = module.params
    spec = spec_of(kind)

    def body(module, client):
        if p.get("id"):
            obj, dummy = client.get(kind["path"], p["id"])
            objects = [obj] if obj else []
        else:
            query = dict(q=p.get("q"), sort=p.get("sort"), limit=p.get("limit"))
            objects = [o for o in client.list(kind["path"], query=query) if isinstance(o, dict)]
            if p.get("name"):
                objects = [o for o in objects if o.get("name") == p["name"]]
        objects = [normalize_refs(o, kind["refs"]) for o in objects]
        module.exit_json(changed=False, objects=[mask_secrets(o, spec) for o in objects])

    run(module, body)
