"""presence-gated-keepalive-checker: offline presence-gate audit."""

from .presence_gated_keepalive import VERDICTS, assess_keepalive, summarize

__all__ = ["VERDICTS", "assess_keepalive", "summarize"]
