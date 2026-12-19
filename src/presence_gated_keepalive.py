"""Offline, pure-function audit of a presence-gated daily keepalive.

Some daily keepalive duties can only run while the owner is personally
present and a device channel is available (for example, warming up an
account in the owner's own browser session). For those duties the
usual cron semantics are wrong in both directions: a day the owner
never came online is not a failure and must not be reported as one,
and yesterday's missed run must not be caught up today. When two
agents share the duty, one claims the day first; a claim left
unfinished by its owner is resumed, not redrawn.

This module classifies one evidence record into a verdict. It does
not schedule, claim, or execute anything. Missing or contradictory
evidence is never classified as a safe skip. Dates are calendar dates
in the caller's local timezone; converting instants to local dates is
the caller's job.
"""

import re
from datetime import date, timedelta

VERDICTS = (
    "run_now",
    "resume_own_claim",
    "skip_user_offline",
    "skip_channel_unavailable",
    "already_done_today",
    "peer_claimed_skip",
    "insufficient_evidence",
)

_BLOCKING = frozenset({"run_now", "resume_own_claim", "insufficient_evidence"})

_FIELDS = frozenset(
    {
        "task_id",
        "today",
        "last_done_date",
        "user_present",
        "channel_available",
        "claimed_by_self",
        "claimed_by_peer",
        "claim_completed",
    }
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date(value):
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _result(task_id, verdict, reasons):
    return {
        "task_id": task_id,
        "verdict": verdict,
        "reasons": reasons,
        # A presence-gated skip is a designed outcome, never a failure.
        "is_failure": verdict == "insufficient_evidence",
    }


def assess_keepalive(record):
    """Classify one presence-gated keepalive record for today.

    ``record`` fields: ``task_id`` (str), ``today`` (YYYY-MM-DD),
    ``last_done_date`` (YYYY-MM-DD or None), ``user_present``
    (bool or None), ``channel_available`` (bool or None),
    ``claimed_by_self`` / ``claimed_by_peer`` / ``claim_completed``
    (bool, default False). Unknown fields reject the whole record
    without echoing field names back.

    Precedence: invalid or contradictory evidence first
    (``insufficient_evidence``); then done-today; then peer claim;
    then own unfinished claim; then presence/channel skips; otherwise
    ``run_now``. A gap since ``last_done_date`` is noted as
    ``missed_no_catchup`` in reasons -- missed days are never made up.
    """
    if not isinstance(record, dict):
        return _result(None, "insufficient_evidence", ["record is not a mapping"])
    task_id = record.get("task_id")
    if not isinstance(task_id, str) or not task_id.strip():
        task_id = None
    if set(record) - _FIELDS:
        return _result(task_id, "insufficient_evidence", ["record has unknown fields"])
    if task_id is None:
        return _result(None, "insufficient_evidence", ["task_id missing or not a string"])

    today = _parse_date(record.get("today"))
    if today is None:
        return _result(task_id, "insufficient_evidence", ["today missing or not YYYY-MM-DD"])

    last_done = None
    if record.get("last_done_date") is not None:
        last_done = _parse_date(record.get("last_done_date"))
        if last_done is None:
            return _result(
                task_id, "insufficient_evidence", ["last_done_date is not YYYY-MM-DD"]
            )
        if last_done > today:
            return _result(
                task_id, "insufficient_evidence", ["last_done_date is in the future"]
            )

    flags = {}
    for name in ("claimed_by_self", "claimed_by_peer", "claim_completed"):
        value = record.get(name, False)
        if type(value) is not bool:
            return _result(task_id, "insufficient_evidence", [name + " must be a bool"])
        flags[name] = value
    if flags["claimed_by_self"] and flags["claimed_by_peer"]:
        return _result(
            task_id,
            "insufficient_evidence",
            ["claimed by both self and peer; claim evidence contradicts itself"],
        )
    if flags["claim_completed"] and not flags["claimed_by_self"]:
        return _result(
            task_id,
            "insufficient_evidence",
            ["claim_completed without an own claim"],
        )

    presence = {}
    for name in ("user_present", "channel_available"):
        value = record.get(name)
        if value is not None and type(value) is not bool:
            return _result(task_id, "insufficient_evidence", [name + " must be bool or null"])
        presence[name] = value

    reasons = []
    if last_done is not None and last_done < today - timedelta(days=1):
        reasons.append("missed_no_catchup: earlier days were missed and are not made up")

    if last_done == today or flags["claim_completed"]:
        reasons.append("today's run is already recorded complete")
        return _result(task_id, "already_done_today", reasons)

    if flags["claimed_by_peer"]:
        reasons.append("a peer agent claimed today; do not duplicate the run")
        return _result(task_id, "peer_claimed_skip", reasons)

    if presence["user_present"] is None or presence["channel_available"] is None:
        return _result(
            task_id,
            "insufficient_evidence",
            ["presence/channel evidence missing; never guess a skip"],
        )

    if not presence["user_present"]:
        if flags["claimed_by_self"]:
            reasons.append("own claim is held and resumes when the owner is present")
        reasons.append("owner not present today; not running is by design, not a failure")
        return _result(task_id, "skip_user_offline", reasons)

    if not presence["channel_available"]:
        if flags["claimed_by_self"]:
            reasons.append("own claim is held until the channel is available")
        reasons.append("required channel unavailable while owner is present")
        return _result(task_id, "skip_channel_unavailable", reasons)

    if flags["claimed_by_self"]:
        reasons.append("own claim from earlier today is unfinished; resume it, do not redraw")
        return _result(task_id, "resume_own_claim", reasons)

    reasons.append("owner present, channel available, not done or claimed today")
    return _result(task_id, "run_now", reasons)


def summarize(records):
    """Aggregate verdicts over an iterable of records.

    A record that fails validation counts as ``insufficient_evidence``
    instead of crashing the summary. If the iterable itself raises
    mid-iteration, partial counts return with ``truncated=True``.
    """
    counts = {verdict: 0 for verdict in VERDICTS}
    blocking = []
    total = 0
    truncated = False
    try:
        iterator = iter(records)
    except TypeError:
        return {"total": 0, "counts": counts, "blocking": [], "truncated": True}
    while True:
        try:
            record = next(iterator)
        except StopIteration:
            break
        except Exception:
            truncated = True
            break
        total += 1
        outcome = assess_keepalive(record)
        counts[outcome["verdict"]] += 1
        if outcome["verdict"] in _BLOCKING:
            blocking.append({"task_id": outcome["task_id"], "verdict": outcome["verdict"]})
    return {"total": total, "counts": counts, "blocking": blocking, "truncated": truncated}
