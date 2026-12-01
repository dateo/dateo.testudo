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

from urllib.parse import quote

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


def find(client, kind, obj_id=None, name=None, scope=None):
    """(object, version, withheld) of the object meant, or (None, None, []).

    withheld names the personal fields Testudo left out of the object (Testudo-Withheld).
    """
    path = kind["path"]
    if obj_id:
        return _read(client, path, obj_id)
    matches = [o for o in client.list(path) if isinstance(o, dict) and o.get("name") == name]
    if scope:
        matches = [o for o in matches if o.get("scope", DEFAULT_SCOPE) == scope]
    if not matches:
        return None, None, []
    if len(matches) > 1:
        raise TestudoError(
            "%d %s objects are named %r (in scopes %s); give scope or id"
            % (len(matches), kind["kind"], name, ", ".join(sorted(str(o.get("scope")) for o in matches))),
            code="ambiguous_name",
        )
    return _read(client, path, matches[0]["id"])


def _read(client, path, obj_id):
    resp = client.read(path, obj_id)
    if resp is None:
        return None, None, []
    return resp.body, resp.version, client.withheld(resp)


def _create_step(kind, desired):
    """The create_with step for a new object: the first whose condition desired meets."""
    steps = kind.get("create_with") or []
    for step in [steps] if isinstance(steps, dict) else steps:
        if all(desired.get(f) == v for f, v in (step.get("when") or {}).items()):
            return step
    return None


def _rotate_step(kind, p, current):
    """The create_with step whose secret is to be sent again (rotate, update_secret=always)."""
    if current is None or p.get("update_secret") != "always":
        return None
    steps = kind.get("create_with") or []
    for step in [steps] if isinstance(steps, dict) else steps:
        secret = step.get("secret") or {}
        if secret.get("rotate") and p.get(secret["option"]) is not None \
                and all(current.get(f) == v for f, v in (step.get("when") or {}).items()):
            return step
    return None


def _filled(kind):
    steps = kind.get("create_with") or []
    return sorted(set(f for step in ([steps] if isinstance(steps, dict) else steps) for f in step.get("sets", [])))


def _str_values(value):
    if not isinstance(value, dict):
        return value
    return {k: (str(v).lower() if isinstance(v, bool) else str(v)) if isinstance(v, (bool, int, float)) else v
            for k, v in value.items()}


def _set_write_only(client, kind, obj_id, value, created):
    """Set the write-only value (a local user's password) through its own endpoint."""
    wo = kind["write_only"]
    path = wo["path"].replace("{id}", quote(obj_id, safe=""))
    try:
        client.request(wo.get("method", "POST"), path, body={wo["field"]: value})
    except TestudoError as e:
        if created:
            e.message = "the %s was created, but setting %s failed: %s" % (kind["kind"], wo["option"], e.message)
        raise


def _present(module, client, kind, current, version, withheld=()):
    p = module.params
    spec = spec_of(kind)
    wo = kind.get("write_only")
    secret = p.get(wo["option"]) if wo else None
    # The write-only value is sent when the object is created, later only with update_secret=always.
    set_secret = secret is not None and (current is None or p.get("update_secret") == "always")
    options = kind.get("options", {})  # fields whose option has another name (kinds.yaml rename)
    desired = {f: p[options.get(f, f)] for f in kind["fields"] if p.get(options.get(f, f)) is not None}
    desired = Resolver(client).resolve_all(prune(desired), kind["refs"])
    for path in kind.get("str_maps", []):
        # Testudo takes only strings in these maps; YAML gives numbers and booleans for 10 or true.
        if path.split("[", 1)[0].split(".", 1)[0] in desired:
            desired = map_path(desired, path, _str_values)
    # x-excluded-with: giving one side clears the other, which the stored object may hold.
    for field, others in kind.get("excludes", {}).items():
        if field in desired:
            for other, zero in others:
                desired.setdefault(other, zero)

    if current is None:
        # Only kinds that may be global default to it (x-scopes); the others need a scope.
        if "scope" in kind["fields"] and kind.get("default_scope"):
            desired.setdefault("scope", kind["default_scope"])
        missing = [f for f in kind["required"] if f not in desired]
        step = _create_step(kind, desired)
        if step and step.get("secret") and p.get(step["secret"]["option"]) is None:
            missing.append(step["secret"]["option"])
        if missing:
            module.fail_json(msg="to create the %s, also give: %s" % (kind["kind"], ", ".join(sorted(missing))))

    if current is not None:
        moved = [f for f in kind.get("fixed", []) if f in desired and desired[f] != current.get(f)]
        if moved:
            module.fail_json(msg="%s cannot change on an existing %s; create a new one (another name) instead"
                             % (", ".join(moved), kind["kind"]))

    changed, payload, diff = compare(desired, current, spec, update_secret=p.get("update_secret") or "on_create")
    if current is not None and withheld:
        # Testudo left personal fields out (no view.personal): they can be neither compared nor
        # kept, and an update would clear them.
        asked = [f for f in withheld if f in desired]
        if asked or changed:
            raise TestudoError(
                "Testudo withholds the personal fields %s of %s %r from this token (it lacks view.personal on "
                "%s); %s" % (", ".join(withheld), kind["kind"], current.get("name"), kind["kind"],
                             "the module cannot compare %s" % ", ".join(asked) if asked
                             else "an update would clear them"),
                code="withheld",
            )
    # A secret a create_with step stores, sent again with update_secret=always (rotate):
    # the step answers a new reference, which replaces the stored one.
    rotate = _rotate_step(kind, p, current)
    changed = changed or bool(rotate)
    result = dict(changed=changed or set_secret)
    if module._diff:
        result["diff"] = diff
    if not changed:
        result["object"] = mask_secrets(current, spec)
        if set_secret and not module.check_mode:
            _set_write_only(client, kind, current["id"], secret, created=False)
        module.exit_json(**result)

    if current is not None:
        # Read-only secrets (such as a WireGuard tunnel's key_ref) go back as Testudo answered
        # them, masked: Testudo keeps the stored value only where it gets the mask back, and
        # would clear a field that is missing from the update.
        for field in kind["read_only"]:
            if field in kind["secrets"] and field in current:
                payload[field] = current[field]
        # Read-only fields a create_with step filled (a certificate's not_after): Testudo keeps
        # what the client sends, so they go back as they are.
        for field in _filled(kind):
            if field in kind["read_only"] and field not in kind["secrets"] and field in current:
                payload[field] = current[field]

    writer = Writer(client, changeset=p.get("changeset"))
    step = _create_step(kind, desired) if current is None else None
    if step and not module.check_mode:
        # Fields Testudo makes for a new object, such as a WireGuard tunnel's key pair or an
        # issued certificate: the private key stays in Testudo's secret store, the answer names it.
        body = {f: desired[f] for f in step.get("body", []) if f in desired}
        if step.get("secret"):
            body[step["secret"]["field"]] = p[step["secret"]["option"]]
        made = client.request("POST", step["path"], body=body or None).body or {}
        for field in step["sets"]:
            if field not in made:
                raise TestudoError("%s did not return %s" % (step["path"], field))
            payload[field] = made[field]
        if module._diff:
            result["diff"]["after"] = mask_secrets(payload, spec)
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
        if rotate:
            made = client.request("POST", rotate["path"],
                                  body={rotate["secret"]["field"]: p[rotate["secret"]["option"]]}).body or {}
            for field in rotate["sets"]:
                if field not in made:
                    raise TestudoError("%s did not return %s" % (rotate["path"], field))
                payload[field] = made[field]
        r = writer.update(kind["path"], current["id"], payload, version)

    obj = r.object if r.object and r.changeset is None else dict(payload, id=payload.get("id") or current["id"])
    result["object"] = mask_secrets(obj, spec)
    result.update(r.result())
    if set_secret:
        _set_write_only(client, kind, obj.get("id") or payload["id"], secret, created=current is None)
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
    wo = kind.get("write_only")
    if wo and p.get(wo["option"]) is not None and p.get("changeset"):
        # Its endpoint writes at once; a change set cannot hold it.
        module.fail_json(msg="%s cannot be recorded in a change set; set it without changeset" % wo["option"])

    def body(module, client):
        current, version, withheld = find(client, kind, p.get("id"), p.get("name"), p.get("scope"))
        if p["state"] == "absent":
            _absent(module, client, kind, current, version)
        else:
            _present(module, client, kind, current, version, withheld)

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
        module.exit_json(changed=False, objects=[mask_secrets(o, spec) for o in objects])

    run(module, body)
