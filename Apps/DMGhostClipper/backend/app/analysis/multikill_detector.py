"""Deterministic grouping of confirmed, distinct elimination events."""

from .combat_events import CombatEvent, Confidence, identifier


KILL_SEQUENCE_GAP_SECONDS = 5.0


def category_for_kill_count(count: int) -> str:
    """Return one label for the whole sequence; five or more remain one sequence."""
    if count == 2:
        return "double_kill"
    if count == 3:
        return "triple_kill"
    if count == 4:
        return "quad_kill"
    if count >= 5:
        return "multi_kill"
    raise ValueError("A multi-kill sequence requires at least two eliminations.")


def group_kills(
    kills,
    boundaries=(),
    max_gap=5.0,
    max_duration=None,
    activity_times=(),
):
    """Group consecutive confirmed kills when each inter-kill gap is <= max_gap.

    max_duration and activity_times remain accepted for compatibility with V4
    callers, but are deliberately not used: a chain is not cut by its total
    duration or by the absence of an unrelated activity signal.
    HUD banners such as DOUBLE KILL are not child kills; only persisted
    category == 'kill' events can form a sequence.
    """
    gap = float(max_gap)
    if gap <= 0:
        raise ValueError("max_gap tem de ser superior a zero.")

    unique = {
        event.id: event
        for event in kills
        if event.category == "kill" and event.confidence.level != "weak"
    }
    ordered = sorted(unique.values(), key=lambda event: event.notification_time)
    groups = []
    chain = []

    def emit():
        if len(chain) < 2:
            return

        child_ids = [event.id for event in chain]
        count = len(chain)
        lineage = [
            {
                "category": category_for_kill_count(prefix_count),
                "child_ids": child_ids[:prefix_count],
            }
            for prefix_count in range(2, count + 1)
        ]
        groups.append(
            CombatEvent(
                id=identifier("sequence", *child_ids),
                category=category_for_kill_count(count),
                notification_time=chain[-1].notification_time,
                uncertainty_interval=(
                    chain[0].uncertainty_interval[0],
                    chain[-1].uncertainty_interval[1],
                ),
                child_ids=child_ids,
                origin="computed_group",
                combat_id=chain[0].combat_id,
                observation_ids=list(
                    dict.fromkeys(
                        observation_id
                        for event in chain
                        for observation_id in event.observation_ids
                    )
                ),
                evidence=[item for event in chain for item in event.evidence],
                conflicts=list(
                    dict.fromkeys(
                        conflict
                        for event in chain
                        for conflict in event.conflicts
                    )
                ),
                confidence=Confidence(
                    level="moderate",
                    score=0.55,
                    reasons=[
                        f"{count} eliminações individuais confirmadas; "
                        f"intervalo máximo consecutivo de {gap:g}s."
                    ],
                ),
                lineage=lineage,
            )
        )

    for event in ordered:
        if chain:
            previous = chain[-1]
            previous_time = float(previous.notification_time)
            current_time = float(event.notification_time)
            elapsed = current_time - previous_time
            interrupted = any(
                previous_time <= boundary_end
                and boundary_start <= current_time
                for boundary_start, boundary_end in boundaries
            )
            same_combat = event.combat_id == previous.combat_id
            if elapsed > gap or elapsed < 0 or interrupted or not same_combat:
                emit()
                chain = []
        chain.append(event)

    emit()
    return groups


def clip_events_for_sequences(events, groups):
    """Return one clip candidate per sequence plus ungrouped standalone highlights.

    Child eliminations remain in the event ledger/statistics, but are omitted
    from the clip candidate list when a sequence already represents them.
    HUD multi-kill banners are modifiers only and never become standalone clips.
    """
    grouped_kill_ids = {
        child_id
        for group in groups
        for child_id in group.child_ids
    }
    banner_categories = {
        "double_kill", "triple_kill", "quad_kill", "multi_kill"
    }
    standalone = [
        event
        for event in events
        if not (
            event.category == "kill" and event.id in grouped_kill_ids
        )
        and event.category not in banner_categories
    ]
    return standalone + list(groups)
