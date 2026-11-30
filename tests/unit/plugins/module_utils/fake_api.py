# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""A scripted stand-in for open_url."""

from __future__ import annotations

import io
import json

from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

BASE = "https://testudo.test:8443/api/v1"


class _Resp:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self._body = body

    def getcode(self):
        return self.status

    def read(self):
        return self._body


class FakeAPI:
    """Answers requests in order from a script of expected calls.

    Each step is (method, path, status, headers, body); body is JSON-encoded
    unless it is bytes. A status of None raises a connection error.
    """

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = []

    def __call__(self, url, method=None, data=None, headers=None, **kwargs):
        parts = urlsplit(url)
        assert parts.path.startswith("/api/v1/"), url
        path = parts.path[len("/api/v1/"):]
        call = dict(method=method, path=path, query={k: v[0] for k, v in parse_qs(parts.query).items()},
                    headers=headers or {}, body=json.loads(data) if data else None, kwargs=kwargs)
        self.calls.append(call)
        assert self.steps, "unexpected request %s %s" % (method, path)
        want_method, want_path, status, resp_headers, body = self.steps.pop(0)
        assert (method, path) == (want_method, want_path), "got %s %s, expected %s %s" % (
            method, path, want_method, want_path)
        if status is None:
            raise URLError("connection refused")
        raw = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else b"")
        if status >= 400:
            raise HTTPError(url, status, "error", resp_headers or {}, io.BytesIO(raw))
        return _Resp(status, resp_headers or {}, raw)

    def done(self):
        assert not self.steps, "requests not made: %s" % self.steps
        return True

    def paths(self):
        return ["%s %s" % (c["method"], c["path"]) for c in self.calls]


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds
