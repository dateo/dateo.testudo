# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""HTTP client for the Testudo configuration API.

Uses only ansible.module_utils.urls.open_url, so the collection needs no
Python packages beyond ansible-core.
"""

from __future__ import annotations

import json
import socket
import time

from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode

from ansible.module_utils.basic import env_fallback
from ansible.module_utils.parsing.convert_bool import boolean
from ansible.module_utils.urls import open_url

USER_AGENT = "dateo.testudo"
API_PATH = "/api/v1"


def connection_argument_spec():
    """The options of the connection doc fragment, as an argument_spec."""
    return dict(
        endpoint=dict(type="str", required=True, fallback=(env_fallback, ["TESTUDO_ENDPOINT"])),
        token=dict(type="str", required=True, no_log=True, fallback=(env_fallback, ["TESTUDO_TOKEN"])),
        validate_certs=dict(type="bool", fallback=(env_fallback, ["TESTUDO_VALIDATE_CERTS"])),
        ca_path=dict(type="path"),
        timeout=dict(type="int", default=120),
    )


class TestudoError(Exception):
    """An error answer of the API (Problem JSON), or a failure to reach it."""

    __test__ = False  # not a pytest class, despite the name

    def __init__(self, message, status=None, code=None, fields=None, problems=None, rolled_back=None,
                 stage=None, phase=None, pending=None, diff=None, used_by=None, current_version=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.fields = fields or []
        self.problems = problems or []
        self.rolled_back = rolled_back
        self.stage = stage
        self.phase = phase
        self.pending = pending
        self.diff = diff or []
        self.used_by = used_by or []
        self.current_version = current_version

    @classmethod
    def from_problem(cls, status, body):
        if not isinstance(body, dict):
            body = {}
        code = body.get("error")
        message = body.get("message") or "HTTP %s" % status
        return cls(
            message,
            status=status,
            code=code,
            fields=body.get("fields"),
            problems=body.get("problems"),
            rolled_back=body.get("rolled_back"),
            stage=body.get("stage"),
            phase=body.get("phase"),
            pending=body.get("pending"),
            diff=body.get("diff"),
            used_by=body.get("used_by"),
            current_version=body.get("current_version"),
        )

    def describe(self):
        """A one-paragraph message for fail_json."""
        parts = [self.message]
        # Testudo's message often names the fields already; add only what it leaves out.
        if self.code == "invalid" and self.fields:
            extra = [t for t in (_field_error(f) for f in self.fields) if t not in self.message]
            if extra:
                parts.append("; ".join(extra))
        if self.code == "inconsistent" and self.problems:
            extra = [t for t in (_problem(p) for p in self.problems) if t not in self.message]
            if extra:
                parts.append("; ".join(extra))
        if self.code == "stage_failed":
            parts.append(
                "stage %s failed during %s; %s"
                % (self.stage or "?", self.phase or "?",
                   "the change was rolled back" if self.rolled_back else "the change was not rolled back")
            )
        if self.code == "conflict":
            changed = ", ".join(sorted({d.get("field", "?") for d in self.diff if isinstance(d, dict)}))
            parts.append(
                "the object changed on the server (now version %s%s); read it again and retry"
                % (self.current_version, ", fields: " + changed if changed else "")
            )
        if self.code == "in_use" and self.used_by:
            extra = [u for u in self.used_by if not (isinstance(u, dict) and u.get("name") and u["name"] in self.message)]
            if extra:
                parts.append("still referenced by " + ", ".join(_use(u) for u in extra))
        if self.code == "pending" and isinstance(self.pending, dict):
            parts.append(
                "change %s by %s waits for confirmation until %s"
                % (self.pending.get("index"), self.pending.get("actor"), self.pending.get("deadline"))
            )
        return ": ".join(p for p in parts if p)

    def result(self):
        """Details for fail_json, next to msg."""
        out = dict(status=self.status, error=self.code)
        for key in ("fields", "problems", "diff", "used_by"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        for key in ("stage", "phase", "rolled_back", "pending", "current_version"):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        return out


def _field_error(f):
    if isinstance(f, dict):
        return "%s: %s" % (f.get("field") or f.get("path") or "?", f.get("message") or f.get("error") or "invalid")
    return str(f)


def _problem(p):
    if isinstance(p, dict):
        where = " ".join(x for x in (p.get("kind"), p.get("name") or p.get("id"), p.get("field")) if x)
        msg = p.get("message") or json.dumps(p, sort_keys=True)
        return "%s: %s" % (where, msg) if where else msg
    return str(p)


def _use(u):
    if isinstance(u, dict):
        return "%s %s" % (u.get("kind", "?"), u.get("name") or u.get("id", "?"))
    return str(u)


class Response:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self.body = body

    def header(self, name):
        return self.headers.get(name.lower())

    @property
    def version(self):
        return parse_etag(self.header("ETag"))


def parse_etag(value):
    """The object version from an ETag such as "12" or W/"12"; None if absent."""
    if not value:
        return None
    value = value.strip()
    if value.startswith("W/"):
        value = value[2:]
    value = value.strip('"')
    try:
        return int(value)
    except ValueError:
        return None


def _headers(info):
    if info is None:
        return {}
    items = info.items() if hasattr(info, "items") else []
    return {k.lower(): v for k, v in items}


def _decode(raw):
    if not raw:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(raw)
    except ValueError:
        return {"message": raw.strip()[:500]}


class TestudoClient:
    """A connection to one Testudo API.

    Retries 503 (no quorum, not the leader, halted) for every method, since the
    server refused the request before doing anything. Connection errors are
    retried for GET only: a write that may have reached the server is not sent
    again.
    """

    __test__ = False  # not a pytest class, despite the name
    RETRY_STATUS = (503,)
    BACKOFF_START = 1.0
    BACKOFF_MAX = 15.0

    def __init__(self, endpoint, token, validate_certs=None, ca_path=None, timeout=120,
                 sleep=time.sleep, clock=time.monotonic):
        endpoint = (endpoint or "").rstrip("/")
        if not endpoint.endswith(API_PATH):
            endpoint += API_PATH
        self.base = endpoint
        self.token = token
        self.validate_certs = True if validate_certs is None else boolean(validate_certs)
        self.ca_path = ca_path
        self.timeout = timeout
        self.sleep = sleep
        self.clock = clock

    @classmethod
    def from_module(cls, module):
        p = module.params
        return cls(p["endpoint"], p["token"], p.get("validate_certs"), p.get("ca_path"), p.get("timeout") or 120)

    def url(self, path, query=None):
        url = self.base + "/" + path.lstrip("/")
        query = {k: v for k, v in (query or {}).items() if v is not None}
        if query:
            url += "?" + urlencode(query)
        return url

    def deadline(self):
        return self.clock() + self.timeout

    def backoff(self, delay, deadline):
        """Sleep before the next attempt; False when that would pass the deadline."""
        if self.clock() + delay > deadline:
            return False
        self.sleep(delay)
        return True

    def request(self, method, path, body=None, query=None, headers=None, deadline=None):
        """Send one request. Returns a Response for 2xx, raises TestudoError otherwise."""
        deadline = deadline or self.deadline()
        delay = self.BACKOFF_START
        while True:
            try:
                return self._send(method, path, body, query, headers)
            except TestudoError as e:
                retry = e.status in self.RETRY_STATUS or (e.status is None and method == "GET")
                if not retry or not self.backoff(delay, deadline):
                    raise
                delay = min(delay * 2, self.BACKOFF_MAX)

    def _send(self, method, path, body, query, headers):
        hdrs = {"Authorization": "Bearer " + self.token, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body)
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        url = self.url(path, query)
        try:
            resp = open_url(
                url,
                method=method,
                data=data,
                headers=hdrs,
                validate_certs=self.validate_certs,
                ca_path=self.ca_path,
                timeout=self.timeout,
                http_agent=USER_AGENT,
                follow_redirects="none",
            )
        except HTTPError as e:
            try:
                raw = e.read()
            except Exception:  # the body is optional
                raw = None
            raise TestudoError.from_problem(e.code, _decode(raw))
        except (URLError, socket.timeout, ConnectionError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise TestudoError("cannot reach Testudo at %s: %s" % (self.base, reason))
        return Response(resp.getcode(), _headers(resp.headers), _decode(resp.read()))

    # --- objects by kind path segment, such as "zones" ---------------------

    def list(self, kinds, query=None):
        resp = self.request("GET", quote(kinds), query=query)
        return resp.body or []

    def get(self, kinds, obj_id):
        """(object, version) or (None, None) when it does not exist."""
        resp = self.read(kinds, obj_id)
        return (resp.body, resp.version) if resp else (None, None)

    def read(self, kinds, obj_id):
        """The Response of GET <kinds>/<id>, or None when it does not exist."""
        try:
            return self.request("GET", "%s/%s" % (quote(kinds), quote(obj_id, safe="")))
        except TestudoError as e:
            if e.status == 404:
                return None
            raise

    @staticmethod
    def withheld(resp):
        """The personal fields Testudo left out of resp for want of view.personal (Testudo-Withheld)."""
        value = resp.header("Testudo-Withheld") if resp else None
        return sorted(f.strip() for f in (value or "").split(",") if f.strip())

    def find(self, kinds, name):
        """(object, version) of the object with this name, or (None, None)."""
        matches = [o for o in self.list(kinds) if isinstance(o, dict) and o.get("name") == name]
        if not matches:
            return None, None
        if len(matches) > 1:
            raise TestudoError("%d %s are named %r; use the id" % (len(matches), kinds, name))
        return self.get(kinds, matches[0]["id"])

    def apply_status(self):
        """GET /apply: {"pending": {...} or None, "index": n}."""
        return self.request("GET", "apply").body or {}
