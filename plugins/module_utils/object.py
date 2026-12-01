# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Desired-vs-current comparison of Testudo objects.

Fields are named by paths: ``name``, ``peer.key``, ``peers[].preshared_key``
(``[]`` stands for every element of a list, ``*`` for every value of a map).

- readOnly fields (set by the server) are never compared or sent.
- x-secret fields come back masked. They count as changed only with
  ``update_secret: always``; otherwise a secret is sent when the object (or the
  list element holding it) is new, and the mask is sent back unchanged so that
  Testudo keeps the stored value.
- Nested objects compare only the keys the user set (unset suboptions are
  None and dropped). Maps (``additionalProperties``, such as labels) and lists
  compare whole.
- The API leaves zero values out of its answers, so a field missing on the
  server equals None, "", 0, false, [] or {}.
"""

from __future__ import annotations

import copy

SECRET_MASK = "********"
_MISSING = object()


class ObjectSpec:
    """What the diff needs to know about a kind, taken from its JSON schema."""

    def __init__(self, read_only=(), secrets=(), maps=()):
        self.read_only = frozenset(read_only)
        self.secrets = tuple(_split(p) for p in secrets)
        self.maps = frozenset(maps)


def _split(path):
    """"peers[].key" -> ("peers", "[]", "key")."""
    out = []
    for part in path.split("."):
        depth = 0
        while part.endswith("[]"):
            part = part[:-2]
            depth += 1
        if part:
            out.append(part)
        out.extend(["[]"] * depth)
    return tuple(out)


def prune(value):
    """Drop None values (unset options) recursively."""
    if isinstance(value, dict):
        return {k: prune(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [prune(v) for v in value]
    return value


def without_read_only(obj, spec):
    return {k: v for k, v in (obj or {}).items() if k not in spec.read_only}


def _zero(value):
    if value is None or value is False:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 0
    return value in ("", [], {})


def _walk(value, cur, path, fn):
    """Return value with fn(leaf, current_leaf) applied at path."""
    if not path:
        return fn(value, cur)
    seg, rest = path[0], path[1:]
    if seg == "[]":
        if not isinstance(value, list):
            return value
        return [
            _walk(v, cur[i] if isinstance(cur, list) and i < len(cur) else _MISSING, rest, fn)
            for i, v in enumerate(value)
        ]
    if not isinstance(value, dict):
        return value
    if seg == "*":
        keys = list(value)
    elif seg in value:
        keys = [seg]
    else:
        return value
    out = dict(value)
    for k in keys:
        out[k] = _walk(value[k], cur.get(k, _MISSING) if isinstance(cur, dict) else _MISSING, rest, fn)
    return out


def _map_secrets(value, cur, spec, fn):
    for path in spec.secrets:
        value = _walk(value, cur, path, fn)
    return value


def mask_secrets(obj, spec):
    """A copy of obj with every set secret replaced by the mask (for diffs and output).

    Always a copy: a diff or result must not share the payload, which may still gain
    fields (from a create_with step) after the diff was made.
    """
    return _map_secrets(copy.deepcopy(obj), None, spec, lambda v, c: SECRET_MASK if not _zero(v) else v)


def _has_secret(value, spec):
    found = []
    _map_secrets(value, None, spec, lambda v, c: found.append(1) if not _zero(v) else None)
    return bool(found)


def _equal(want, have, path, spec):
    """want (partial, pruned) equals have (as the server answered)?"""
    if have is _MISSING:
        have = None
    if _zero(want) and _zero(have):
        return True
    if have is None:
        return False
    if isinstance(want, dict):
        if not isinstance(have, dict):
            return False
        keys = set(want) | set(have) if path in spec.maps else set(want)
        return all(_equal(want.get(k), have.get(k, _MISSING), _sub(path, k), spec) for k in keys)
    if isinstance(want, list):
        if not isinstance(have, list) or len(want) != len(have):
            return False
        return all(_equal(w, h, path + "[]", spec) for w, h in zip(want, have))
    if isinstance(want, bool) or isinstance(have, bool):
        return want is have
    return want == have


def _sub(path, key):
    return key if not path else path + "." + key


def _merge(base, want, path, spec):
    """want laid over base: nested objects merge, maps and lists replace."""
    if isinstance(want, dict) and isinstance(base, dict) and path not in spec.maps:
        out = dict(base)
        for k, v in want.items():
            out[k] = _merge(base.get(k), v, _sub(path, k), spec)
        return out
    return copy.deepcopy(want)


def compare(desired, current, spec, update_secret="on_create"):
    """Compare a desired object with the current one.

    desired holds only what the user set (None values are dropped here).
    current is the object as GET returned it, or None if it does not exist.

    Returns (changed, payload, diff): payload is the body to send (POST when
    current is None, else PUT), diff the before/after dict for --diff with
    secrets masked.
    """
    desired = without_read_only(prune(desired or {}), spec)
    if current is None:
        return True, desired, dict(before={}, after=mask_secrets(desired, spec))

    have = without_read_only(current, spec)
    if update_secret == "always":
        want = desired
        secret_changed = _has_secret(desired, spec)
    else:
        # Keep stored secrets: send the mask back where the server has a value.
        def keep(v, c):
            return SECRET_MASK if c is not _MISSING and not _zero(c) and not _zero(v) else v

        want = _map_secrets(desired, have, spec, keep)
        secret_changed = False

    # Secrets compare as masks on both sides (unless "always", decided above).
    want_cmp = _map_secrets(want, None, spec, lambda v, c: SECRET_MASK if not _zero(v) else v)
    have_cmp = mask_secrets(have, spec)
    changed = secret_changed or not _equal(want_cmp, have_cmp, "", spec)

    payload = _merge(have, want, "", spec)
    diff = dict(before=mask_secrets(have, spec), after=mask_secrets(payload, spec))
    return changed, payload, diff


def map_path(value, path, fn):
    """value with fn(leaf) applied to every leaf at path (such as "peers[].key")."""
    return _walk(value, None, _split(path), lambda v, c: fn(v))
