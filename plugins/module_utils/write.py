# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The write path: commit-confirm in direct mode, recording in changeset mode.

Direct mode (no change set): the write is applied at once. When Testudo
answers ``Testudo-Pending: n``, the change is live but rolls back unless it is
confirmed in time. We confirm only when ``GET /apply`` shows that the pending
change is ours (``index == n``); another actor's change is never confirmed.
``Testudo-Applied-Directly`` means nothing running changed and there is nothing
to confirm. While another change waits for confirmation, the API answers 423;
we back off (1 s, 2 s, 4 s, ... up to 15 s) until the timeout. If the confirm
fails, we roll back once (only our own change) and fail.

Changeset mode: the write goes to ``?changeset=<id>`` and is only recorded
(202); the change set is applied and confirmed later by dateo.testudo.apply.
"""

from __future__ import annotations

from urllib.parse import quote

from ansible_collections.dateo.testudo.plugins.module_utils.client import TestudoError


class WriteResult:
    def __init__(self, status, obj=None, version=None, pending_index=None, confirm_by=None,
                 applied_directly=False, confirmed=False, changeset=None):
        self.status = status
        self.object = obj
        self.version = version
        self.pending_index = pending_index
        self.confirm_by = confirm_by
        self.applied_directly = applied_directly
        self.confirmed = confirmed
        self.changeset = changeset

    def result(self):
        """Details for exit_json."""
        out = {}
        if self.changeset is not None:
            out["changeset"] = self.changeset
        elif self.applied_directly:
            out["apply"] = dict(applied_directly=True)
        elif self.pending_index is not None:
            out["apply"] = dict(index=self.pending_index, confirmed=self.confirmed)
        return out


class Writer:
    BACKOFF_START = 1.0
    BACKOFF_MAX = 15.0

    def __init__(self, client, changeset=None, rollback_on_failure=True):
        self.client = client
        self.changeset = changeset
        self.rollback_on_failure = rollback_on_failure

    # --- object writes -----------------------------------------------------

    def create(self, kinds, obj):
        return self.write("POST", quote(kinds), body=obj)

    def update(self, kinds, obj_id, obj, version):
        return self.write("PUT", "%s/%s" % (quote(kinds), quote(obj_id, safe="")), body=obj, version=version)

    def delete(self, kinds, obj_id, version):
        return self.write("DELETE", "%s/%s" % (quote(kinds), quote(obj_id, safe="")), version=version)

    def apply(self, changesets, note=None, confirm=True):
        """POST /apply for change sets; confirm=False leaves the change pending."""
        body = {"changesets": list(changesets)}
        if note:
            body["note"] = note
        return self.write("POST", "apply", body=body, confirm=confirm, direct=True)

    def write(self, method, path, body=None, version=None, confirm=True, direct=False):
        """Send a write. direct=True ignores self.changeset (for /apply)."""
        headers = {}
        if version is not None:
            headers["If-Match"] = '"%d"' % version
        changeset = None if direct else self.changeset
        query = {"changeset": changeset} if changeset else None
        deadline = self.client.deadline()

        resp = self._send_waiting(method, path, body, query, headers, deadline)

        if changeset:
            info = resp.body if isinstance(resp.body, dict) else {}
            return WriteResult(resp.status, changeset=dict(
                id=info.get("changeset") or resp.header("Testudo-Changeset") or changeset,
                version=info.get("changeset_version"),
                ops=info.get("ops"),
            ))

        obj = resp.body if isinstance(resp.body, dict) else None
        if resp.header("Testudo-Applied-Directly") is not None:
            return WriteResult(resp.status, obj, resp.version, applied_directly=True)

        pending = resp.header("Testudo-Pending")
        if pending is None:
            # Nothing to confirm was announced.
            return WriteResult(resp.status, obj, resp.version)
        try:
            index = int(pending)
        except ValueError:
            raise TestudoError("Testudo-Pending is not an index: %r" % pending)
        confirm_by = resp.header("Testudo-Confirm-By")
        if confirm:
            self.confirm(index, confirm_by)
        return WriteResult(resp.status, obj, resp.version, pending_index=index, confirm_by=confirm_by,
                           confirmed=confirm)

    def _send_waiting(self, method, path, body, query, headers, deadline):
        """Send, retrying while another change waits for confirmation (423)."""
        delay = self.BACKOFF_START
        while True:
            try:
                return self.client.request(method, path, body=body, query=query, headers=headers, deadline=deadline)
            except TestudoError as e:
                if e.status != 423:
                    raise
                if not self.client.backoff(delay, deadline):
                    raise TestudoError(
                        "gave up after %ss: %s" % (self.client.timeout, e.describe()),
                        status=423, code="pending", pending=e.pending,
                    )
                delay = min(delay * 2, self.BACKOFF_MAX)

    # --- commit-confirm ----------------------------------------------------

    def confirm(self, index, confirm_by=None):
        """Confirm our pending change ``index``, never someone else's."""
        self.expect_pending(index, confirm_by)
        try:
            self.client.request("POST", "apply/confirm")
        except TestudoError as e:
            rolled_back = self.rollback_on_failure and self._rollback_own(index)
            msg = "confirming change %d failed: %s" % (index, e.describe())
            if rolled_back:
                msg += "; the change was rolled back"
            else:
                msg += "; Testudo rolls it back by itself at %s" % (confirm_by or "its deadline")
            raise TestudoError(msg, status=e.status, code="confirm_failed", rolled_back=rolled_back)

    def rollback(self, index, reason=None):
        """Roll back our pending change ``index``, never someone else's."""
        self.expect_pending(index, verb="rolling back")
        self.client.request("POST", "apply/rollback", body={"reason": reason or "dateo.testudo: rollback of change %d" % index})

    def expect_pending(self, index, confirm_by=None, verb="confirming"):
        """The pending change, after checking that it is ``index``."""
        pending = self.client.apply_status().get("pending")
        if not isinstance(pending, dict) or pending.get("index") != index:
            msg = "change %d is not the one waiting for confirmation (%s); not %s another actor's change" % (
                index, _describe_pending(pending), verb)
            if confirm_by:
                msg += ". Testudo rolls change %d back by itself at %s if it is still pending" % (index, confirm_by)
            raise TestudoError(msg, code="foreign_pending", pending=pending)
        return pending

    def _rollback_own(self, index):
        """Roll back change ``index`` once, best effort, if it is still ours and pending."""
        try:
            pending = self.client.apply_status().get("pending")
            if not isinstance(pending, dict) or pending.get("index") != index:
                return False
            self.client.request("POST", "apply/rollback",
                                body={"reason": "dateo.testudo: confirming change %d failed" % index})
            return True
        except TestudoError:
            return False


def _describe_pending(pending):
    if not isinstance(pending, dict):
        return "nothing is pending"
    return "change %s by %s is pending" % (pending.get("index"), pending.get("actor") or "someone else")
