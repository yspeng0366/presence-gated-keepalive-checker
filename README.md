# presence-gated-keepalive-checker

Offline, pure-function audit of a **presence-gated daily keepalive**.

Some daily keepalive duties can only run while the owner is personally
present and a device channel is available — for example, warming up an
account in the owner's own browser session, where an unattended run
would be useless or worse. For those duties, ordinary cron semantics
are wrong in both directions:

- A day the owner never came online is **not a failure** and must not
  be reported as one (no alarm fatigue, no red dashboard for a
  designed outcome).
- Yesterday's missed run is **not caught up** today; each day stands
  alone.
- When two agents share the duty, one claims the day first. An
  unfinished claim by its owner is **resumed**, not redrawn; a peer's
  claim means skip, not duplicate.

This checker takes the evidence — today's local date, last completed
date, presence, channel availability, claim state — and classifies
the record. It does not schedule, claim, or execute anything. No
network, no filesystem, no clock. Python standard library only.

## Usage

```python
from presence_gated_keepalive import assess_keepalive, summarize

# Example record — every value below is an illustrative placeholder,
# not a real keepalive record. Dates are the caller's local dates.
record = {
    "task_id": "example-keepalive-1",
    "today": "2026-01-02",          # example local date
    "last_done_date": "2026-01-01", # example last completed date
    "user_present": True,
    "channel_available": True,
    "claimed_by_self": False,
    "claimed_by_peer": False,
    "claim_completed": False,
}

assess_keepalive(record)
# {"task_id": "example-keepalive-1", "verdict": "run_now",
#  "reasons": [...], "is_failure": False}

summarize([record, ...])
# {"total": ..., "counts": {verdict: n, ...},
#  "blocking": [{"task_id": ..., "verdict": ...}, ...],
#  "truncated": False}  # True if the input iterable raised mid-iteration
```

## Fields

| Field | Type | Meaning |
|---|---|---|
| `task_id` | str (required) | Identifier echoed back in results |
| `today` | `YYYY-MM-DD` (required) | Caller's local calendar date |
| `last_done_date` | `YYYY-MM-DD` or null | Last local date the duty completed |
| `user_present` | bool or null | Owner present now; null = unknown |
| `channel_available` | bool or null | Required channel usable; null = unknown |
| `claimed_by_self` | bool (default false) | This agent claimed today |
| `claimed_by_peer` | bool (default false) | A peer agent claimed today |
| `claim_completed` | bool (default false) | Own claim already completed |

Dates are calendar dates in the caller's local timezone; converting
instants to local dates is the caller's job, and datetimes are
rejected so the timezone decision cannot be smuggled in. Unknown
fields reject the whole record, and the rejection never echoes field
names back.

## Verdicts

| Verdict | Meaning | Failure? |
|---|---|---|
| `run_now` | Owner present, channel up, not done/claimed | no |
| `resume_own_claim` | Own unfinished claim; resume, don't redraw | no |
| `skip_user_offline` | Owner absent; by design, claim held if any | **no** |
| `skip_channel_unavailable` | Owner present, channel down | no |
| `already_done_today` | Completion evidence for today exists | no |
| `peer_claimed_skip` | Peer claimed today; don't duplicate | no |
| `insufficient_evidence` | Missing/contradictory evidence | yes |

Precedence: invalid or contradictory evidence first; then done-today
(completion evidence stands even if presence is unknown); then peer
claim; then presence/channel skips; then own-claim resume; otherwise
`run_now`. Missing presence evidence is never guessed into a skip.
A gap since `last_done_date` adds a `missed_no_catchup` note to
`reasons` — missed days are recorded, never made up.

## How this differs from a presence-gated scheduler

| | Presence-gated scheduler | This checker |
|---|---|---|
| Role | Fires jobs when the owner is active | Audits evidence, returns a verdict |
| Runtime | Daemon, timers, OS presence APIs | Pure function, no clock, no I/O |
| Offline day | Job silently doesn't fire | Explicit `skip_user_offline`, `is_failure=False` |
| Missed days | Catch-up is a scheduler feature | `missed_no_catchup`: recorded, never made up |
| Two agents | Locking is your problem | Claim/resume/peer-skip verdicts built in |
| Unknown presence | Treated as absent | `insufficient_evidence`, never a guessed skip |

## Scope

This is a shell: the pure-function classifier, its tests, and the
record shape. Claiming, presence detection, and the keepalive work
itself belong to the caller.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT
