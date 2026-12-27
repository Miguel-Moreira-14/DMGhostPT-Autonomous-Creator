"""Ordinal-only kill sequence grouping for the realtime Observer.

Only explicit, increasing HUD ordinal counters (1ST KILL, 2ND KILL, ...)
are individual eliminations. Consecutive confirmed kills no more than ten
seconds apart share one sequence and one clip request. Multi-kill banners
are supporting modifiers and never create or increment a kill.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any


_ORDINAL_SIGNATURE = re.compile(
    r"(?:^|\|)ORDINAL:(\d{1,3})(?:ST|ND|RD|TH)KILL(?=$|\|)",
    re.IGNORECASE,
)
_ORDINAL_TEXT = re.compile(
    r"\b(\d{1,3})\s*(?:ST|ND|RD|TH)\s*[:.,;|]?\s*KILL\b",
    re.IGNORECASE,
)


def sequence_category(count: int) -> str:
    if count == 2:
        return "double_kill"
    if count == 3:
        return "triple_kill"
    if count == 4:
        return "quad_kill"
    if count >= 5:
        return "multi_kill"
    raise ValueError("Uma sequência necessita de pelo menos duas eliminações.")


def candidate_kill_ordinal(candidate: dict[str, Any]) -> int | None:
    if not isinstance(candidate, dict):
        return None
    value = candidate.get("kill_ordinal")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    signature = str(candidate.get("individual_kill_signature") or "")
    match = _ORDINAL_SIGNATURE.search(signature)
    if match:
        return int(match.group(1))
    matches = list(_ORDINAL_TEXT.finditer(str(candidate.get("ocr_text") or "")))
    return max((int(item.group(1)) for item in matches), default=None)


def is_individual_elimination(result: dict[str, Any] | None) -> bool:
    if not isinstance(result, dict) or result.get("decision") != "save_clip":
        return False
    return str(result.get("category", "")).casefold() in {
        "elimination", "kill", "headshot_elimination"
    }


def has_individual_kill_signal(candidate: dict[str, Any]) -> bool:
    return (
        "ordinal_kill" in set(candidate.get("signals", []))
        and candidate_kill_ordinal(candidate) is not None
    )


def is_sequence_modifier(result: dict[str, Any] | None) -> bool:
    if not isinstance(result, dict):
        return False
    return str(result.get("category", "")).casefold() in {
        "double_kill", "triple_kill", "quad_kill", "fury_kill", "multi_kill"
    }


def _event_detail(candidate: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": str(candidate["event_id"]),
        "kill_ordinal": candidate_kill_ordinal(candidate),
        "observed_at": candidate.get("observed_at"),
        "elapsed_seconds": round(float(candidate.get("elapsed_seconds", 0.0)), 3),
        "notification_duration_seconds": round(
            float(candidate.get("notification_duration_seconds", 0.0)), 3
        ),
        "first_seen_monotonic": float(
            candidate.get("first_seen_monotonic", candidate.get("last_seen_monotonic", 0.0))
        ),
        "last_seen_monotonic": float(
            candidate.get("last_seen_monotonic", candidate.get("first_seen_monotonic", 0.0))
        ),
        "signals": list(candidate.get("signals", [])),
        "decision_source": candidate.get("decision_source", "hud_ocr"),
        "category": str(result.get("category", "elimination")),
        "event_summary": str(result.get("event_summary", "")),
        "visible_evidence": result.get("visible_evidence", []),
    }


class KillSequenceTracker:
    """Group ordinal kills when consecutive kill starts are at most ten seconds apart."""

    def __init__(self, gap_seconds: float = 10.0) -> None:
        self.gap_seconds = float(gap_seconds)
        if not (0.1 <= self.gap_seconds <= 30.0):
            raise ValueError("gap_seconds tem de estar entre 0,1 e 30 segundos.")
        self._active: dict[str, Any] | None = None
        self._pending_modifiers: list[dict[str, Any]] = []
        self._seen_event_ids: set[str] = set()
        self._seen_kill_ordinals: set[int] = set()
        self._last_kill_ordinal: int | None = None

    @property
    def active_event_count(self) -> int:
        return len(self._active["events"]) if self._active else 0

    @property
    def due_at(self) -> float | None:
        return self._active.get("due_at") if self._active else None

    @property
    def active_event_ids(self) -> list[str]:
        if not self._active:
            return []
        return [item["event_id"] for item in self._active["events"]]

    def reset(self) -> None:
        self._active = None
        self._pending_modifiers.clear()
        self._seen_event_ids.clear()
        self._seen_kill_ordinals.clear()
        self._last_kill_ordinal = None

    def add_modifier(
        self, candidate: dict[str, Any], result: dict[str, Any]
    ) -> bool:
        modifier_time = float(
            candidate.get("first_seen_monotonic", candidate.get("last_seen_monotonic", 0.0))
        )
        detail = {
            "event_id": str(candidate.get("event_id", "")),
            "category": str(result.get("category", "")),
            "observed_at": candidate.get("observed_at"),
            "elapsed_seconds": round(float(candidate.get("elapsed_seconds", 0.0)), 3),
            "first_seen_monotonic": modifier_time,
            "event_summary": str(result.get("event_summary", "")),
        }
        if self._active:
            last_kill = float(self._active["events"][-1]["first_seen_monotonic"])
            first_kill = float(self._active["events"][0]["first_seen_monotonic"])
            if first_kill - self.gap_seconds <= modifier_time <= last_kill + self.gap_seconds:
                self._active["modifiers"].append(detail)
                return True
        self._pending_modifiers.append(detail)
        cutoff = modifier_time - self.gap_seconds
        self._pending_modifiers = [
            item for item in self._pending_modifiers
            if float(item["first_seen_monotonic"]) >= cutoff
        ]
        return False

    def add_kill(
        self, candidate: dict[str, Any], result: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not is_individual_elimination(result):
            raise ValueError("add_kill só aceita eliminações individuais confirmadas.")
        if not has_individual_kill_signal(candidate):
            raise ValueError("add_kill exige um contador ordinal de kill válido.")

        detail = _event_detail(candidate, result)
        event_id = detail["event_id"]
        ordinal = int(detail["kill_ordinal"])
        if (
            event_id in self._seen_event_ids
            or ordinal in self._seen_kill_ordinals
            or (
                self._last_kill_ordinal is not None
                and ordinal <= self._last_kill_ordinal
            )
        ):
            return None

        self._seen_event_ids.add(event_id)
        self._seen_kill_ordinals.add(ordinal)
        self._last_kill_ordinal = ordinal

        event_time = float(detail["first_seen_monotonic"])
        closed = None
        if self._active:
            previous_time = float(self._active["events"][-1]["first_seen_monotonic"])
            gap = event_time - previous_time
            if gap < 0 or gap > self.gap_seconds:
                closed = self._close_active()

        if self._active is None:
            first_pending = [
                modifier for modifier in self._pending_modifiers
                if event_time - self.gap_seconds
                <= modifier["first_seen_monotonic"]
                <= event_time + self.gap_seconds
            ]
            self._active = {"events": [], "modifiers": first_pending, "due_at": 0.0}
            self._pending_modifiers = [
                modifier for modifier in self._pending_modifiers
                if modifier not in first_pending
            ]

        self._active["events"].append(detail)
        self._active["due_at"] = event_time + self.gap_seconds
        return closed

    def flush(self, now: float, blocked: bool = False) -> dict[str, Any] | None:
        if not self._active or blocked:
            return None
        if float(now) <= float(self._active["due_at"]):
            return None
        return self._close_active()

    def close_now(self) -> dict[str, Any] | None:
        return self._close_active()

    def _close_active(self) -> dict[str, Any] | None:
        active = self._active
        self._active = None
        if not active or not active["events"]:
            return None
        events = active["events"]
        event_ids = [item["event_id"] for item in events]
        digest = hashlib.sha256("|".join(event_ids).encode("utf-8")).hexdigest()[:12].upper()
        first, last = events[0], events[-1]
        is_sequence = len(events) >= 2
        category = sequence_category(len(events)) if is_sequence else "elimination"
        sequence_id = f"SEQ-{digest}" if is_sequence else None
        return {
            "record_type": "sequence" if is_sequence else "elimination_clip",
            "sequence_id": sequence_id,
            "event_id": sequence_id or event_ids[0],
            "category": category,
            "event_count": len(events),
            "event_ids": event_ids,
            "event_details": events,
            "modifiers": active["modifiers"],
            "start_observed_at": first.get("observed_at"),
            "end_observed_at": last.get("observed_at"),
            "start_seconds": first["elapsed_seconds"],
            "end_seconds": last["elapsed_seconds"],
            "first_seen_monotonic": first["first_seen_monotonic"],
            "last_seen_monotonic": last["last_seen_monotonic"],
            "gap_seconds": self.gap_seconds,
            "clip_id": f"CLIP-{digest}",
            "clip_category": category,
        }
