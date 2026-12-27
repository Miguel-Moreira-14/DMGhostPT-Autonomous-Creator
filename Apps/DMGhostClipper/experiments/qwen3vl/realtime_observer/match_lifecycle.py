from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass


START_PATTERNS = (
    re.compile(r"\bWARM(?:ING)?\s*[- ]?UP\b", re.IGNORECASE),
    re.compile(r"\bPRE\s*[- ]?GAME\b", re.IGNORECASE),
    re.compile(r"\bMATCH\s+START(?:ING)?\b", re.IGNORECASE),
    re.compile(r"\bDEPLOYMENT\s+IN\s+PROGRESS\b", re.IGNORECASE),
    re.compile(r"\bDEPLOYING\b", re.IGNORECASE),
    re.compile(r"\bINSERTION\s+IN\s+PROGRESS\b", re.IGNORECASE),
    re.compile(r"\bSQUAD\s+DEPLOYED\b", re.IGNORECASE),
)

ACTIVE_PATTERNS = (
    re.compile(r"\bGULAG\b", re.IGNORECASE),
    re.compile(r"\bCIRCLE\s+(?:CLOSING|COLLAPSING)\b", re.IGNORECASE),
    re.compile(r"\bGAS\s+IS\s+MOVING\b", re.IGNORECASE),
    re.compile(r"\bLOADOUT\s+DROP\b", re.IGNORECASE),
    re.compile(r"\bBUY\s+STATION\b", re.IGNORECASE),
    re.compile(r"\bSAFE\s+ZONE\b", re.IGNORECASE),
    re.compile(r"\bREDEPLOY(?:MENT)?\b", re.IGNORECASE),
    re.compile(r"\bCONTRACT\s+(?:STARTED|ACCEPTED|COMPLETE)\b", re.IGNORECASE),
    re.compile(r"\bRESURGENCE\s+(?:COUNTDOWN|DISABLED)\b", re.IGNORECASE),
)

MENU_MAP_PATTERNS = (
    re.compile(r"\bMATCH\s*STATUS\b", re.IGNORECASE),
    re.compile(r"\bSCOREBOARD\b", re.IGNORECASE),
    re.compile(r"\bGULAG\s+TIMER\b", re.IGNORECASE),
    re.compile(r"\bCIRCLE\s+TIMER\b", re.IGNORECASE),
    re.compile(r"\bLEGEND\b", re.IGNORECASE),
    re.compile(r"\bSQUAD\s+PING\b", re.IGNORECASE),
)

MATCHMAKING_PATTERNS = (
    re.compile(r"\bSEARCHING\s+FOR\s+PLAYERS\b", re.IGNORECASE),
    re.compile(r"\bSEARCHING\s+FOR\s+A\s+MATCH\b", re.IGNORECASE),
)

WARZONE_HOME_PATTERNS = {
    "warzone": re.compile(r"\bWARZONE\b", re.IGNORECASE),
    "find_match": re.compile(r"\bFIND\s+A\s+MATCH\b", re.IGNORECASE),
    "camos": re.compile(r"\bCAMOS?\b", re.IGNORECASE),
    "party": re.compile(r"\bPARTY\b", re.IGNORECASE),
    "online": re.compile(r"\bONLINE\b", re.IGNORECASE),
    "view_all_friends": re.compile(r"\bVIEW\s+ALL\s+FRIENDS\b", re.IGNORECASE),
    "squad_fill": re.compile(r"\bSQUAD\s+FILL\b", re.IGNORECASE),
    "player_list": re.compile(r"\bPLAYER\s+LIST\b", re.IGNORECASE),
    "air_summary": re.compile(r"\bOPEN\s+AIR\s+SUMMARY\b", re.IGNORECASE),
}

PRE_MATCH_PATTERNS = {
    "select_class": re.compile(r"\bSELECT\s+CLASS\b", re.IGNORECASE),
    "custom_class": re.compile(r"\bCUSTOM\s+CLASS\b", re.IGNORECASE),
    "casual_resurgence": re.compile(r"\bCASUAL\s+RESURGENCE\b", re.IGNORECASE),
    "rebirth_island": re.compile(r"\bREBIRTH\s+ISLAND\b", re.IGNORECASE),
}

PING_PATTERN = re.compile(r"\bPING\s*[:=]?\s*\d+\s*MS\b", re.IGNORECASE)
PACKET_LOSS_PATTERN = re.compile(
    r"\bPACKET\s+LOSS\s*[:=]?\s*\d+(?:[.,]\d+)?\s*%?\b", re.IGNORECASE
)


def is_map_or_scoreboard(text: str) -> bool:
    matches = {
        index for index, pattern in enumerate(MENU_MAP_PATTERNS)
        if pattern.search(text or "")
    }
    if 1 in matches and matches.intersection({0, 2, 3, 4, 5}):
        return True
    if 0 in matches and matches.intersection({2, 3, 4, 5}):
        return True
    return len(matches) >= 3


def is_matchmaking_screen(text: str) -> bool:
    return any(pattern.search(text or "") for pattern in MATCHMAKING_PATTERNS)


def is_pre_match_class_screen(text: str) -> bool:
    """The Select Class screen is pre-lobby, not gameplay."""
    found = {
        name for name, pattern in PRE_MATCH_PATTERNS.items()
        if pattern.search(text or "")
    }
    if "select_class" in found:
        return True
    return "custom_class" in found and bool(
        found.intersection({"casual_resurgence", "rebirth_island"})
    )


def is_warzone_home_menu(text: str) -> bool:
    """Match the user's idle Warzone home screen, not the matchmaking lobby."""
    if not isinstance(text, str) or not text.strip():
        return False
    if is_matchmaking_screen(text):
        return False
    matches = {
        name for name, pattern in WARZONE_HOME_PATTERNS.items()
        if pattern.search(text)
    }
    home_controls = matches.intersection({"squad_fill", "player_list", "air_summary"})
    has_home_identity = "warzone" in matches and (
        "find_match" in matches or ("camos" in matches and bool(home_controls))
    )
    has_navigation = bool(
        matches.intersection({"camos", "squad_fill", "player_list", "air_summary"})
    )
    has_social_panel = (
        "party" in matches
        and bool(matches.intersection({"online", "view_all_friends"}))
    )
    return has_home_identity and has_navigation and has_social_panel


@dataclass(frozen=True)
class MatchTransition:
    event: str
    signal: str
    confirmations: int


def match_signal(text: str) -> tuple[str | None, str | None]:
    """Classify a sample using the six supplied Warzone lifecycle references."""
    if not isinstance(text, str) or not text.strip():
        return None, None
    normalized = re.sub(r"\s+", " ", text).strip()

    # The idle home menu is the definitive end-of-match signal. It is intentionally
    # checked before all other states and is distinct from the searching lobby.
    if is_warzone_home_menu(normalized):
        return "end", "WARZONE MAIN MENU"

    # These screens must not start/stop a match recording.
    if is_matchmaking_screen(normalized) or is_pre_match_class_screen(normalized):
        return None, None
    if is_map_or_scoreboard(normalized):
        return None, None

    for pattern in START_PATTERNS:
        match = pattern.search(normalized)
        if match:
            return "start", match.group(0).upper()
    for pattern in ACTIVE_PATTERNS:
        match = pattern.search(normalized)
        if match:
            return "active", match.group(0).upper()

    # The supplied helicopter/deployment screenshot has the live network HUD
    # (PING + PACKET LOSS), while the preceding Select Class screen is excluded
    # above. This catches the first in-world deployment view even without OCR text
    # such as "DEPLOYING".
    if PING_PATTERN.search(normalized) and PACKET_LOSS_PATTERN.search(normalized):
        return "active", "WARZONE DEPLOYMENT HUD"
    return None, None


class MatchLifecycleDetector:
    """Require repeated evidence to start; the unique home menu ends immediately."""

    def __init__(self, window_size: int = 5, start_confirmations: int = 3,
                 end_confirmations: int = 3) -> None:
        if window_size < 1:
            raise ValueError("window_size tem de ser positivo.")
        if not 1 <= start_confirmations <= window_size:
            raise ValueError("start_confirmations fora da janela.")
        if not 1 <= end_confirmations <= window_size:
            raise ValueError("end_confirmations fora da janela.")
        self.window_size = int(window_size)
        self.start_confirmations = int(start_confirmations)
        # Retained for constructor/config compatibility. Main-menu termination
        # is deliberately immediate and does not use this threshold.
        self.end_confirmations = int(end_confirmations)
        self._start_samples: deque[str] = deque(maxlen=self.window_size)
        self._end_samples: deque[str] = deque(maxlen=self.window_size)
        self.in_match = False
        self.last_signal = ""

    def observe(self, text: str) -> MatchTransition | None:
        kind, signal = match_signal(text)

        if self.in_match and kind == "end":
            self.in_match = False
            self.last_signal = signal or "WARZONE MAIN MENU"
            self._start_samples.clear()
            self._end_samples.clear()
            return MatchTransition("ended", self.last_signal, 1)

        if not self.in_match:
            if kind in {"start", "active"}:
                self._start_samples.append(signal or kind)
            else:
                self._start_samples.append("")
            self._end_samples.clear()
            hits = [item for item in self._start_samples if item]
            if len(hits) >= self.start_confirmations:
                self.in_match = True
                self.last_signal = hits[-1]
                self._start_samples.clear()
                return MatchTransition("started", self.last_signal, len(hits))
        return None

    def force_start(self, signal: str = "MANUAL") -> MatchTransition:
        self.in_match = True
        self.last_signal = signal
        self._start_samples.clear()
        self._end_samples.clear()
        return MatchTransition("started", signal, self.start_confirmations)

    def force_end(self, signal: str = "MANUAL") -> MatchTransition:
        self.in_match = False
        self.last_signal = signal
        self._start_samples.clear()
        self._end_samples.clear()
        return MatchTransition("ended", signal, self.end_confirmations)
