"""Versioned combat contracts. IDs are assigned locally, never by a model."""
import hashlib
import json
import re
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal


def identifier(kind, *parts):
    payload = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256((kind + payload).encode()).hexdigest()[:32]


def normalize(text):
    return re.sub(r'\s+', ' ', text.upper()).strip()


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Observation(Contract):
    id: str
    time: float
    region: str
    original_text: str
    normalized_text: str
    image: str
    sha256: str
    source: str = 'windows_ocr'
    language: str = ''
    words: list[dict] = Field(default_factory=list)
    transform: dict = Field(default_factory=dict)
    visual_signature: list[float] = Field(default_factory=list)
    validation: Literal['unverified', 'reviewed'] = 'unverified'


class Confidence(Contract):
    level: Literal['weak', 'moderate', 'strong'] = 'weak'
    score: float = Field(default=0.25, ge=0, le=1)
    components: dict = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)
    calibrated: bool = False


class Evidence(Contract):
    observation_id: str
    kind: str = 'ocr'
    time: float
    image: str
    sha256: str
    region: str
    hud_text: str
    detail: str = 'Leitura regional local, por verificar.'
    independent_source: str = 'visual_hud'


class CombatEvent(Contract):
    id: str
    category: Literal['kill', 'double_kill', 'triple_kill', 'quad_kill', 'multi_kill', 'team_wipe']
    action_time: float | None = None
    notification_time: float
    uncertainty_interval: tuple[float, float]
    victim: str | None = None
    observation_ids: list[str] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    confidence: Confidence = Field(default_factory=Confidence)
    review: Literal['pending', 'approved', 'rejected'] = 'pending'
    origin: Literal['hud_notification', 'computed_group'] = 'hud_notification'
    child_ids: list[str] = Field(default_factory=list)
    lineage: list[dict] = Field(default_factory=list)
    complete: bool = True
    combat_id: str = ''


def observation(record, region, digest):
    return Observation(id=identifier('observation', record['time'], record['image'], region['name'], region['text']),
        time=record['time'], region=region['name'], original_text=region['text'],
        normalized_text=normalize(region['text']), image=record['image'], sha256=digest,
        language=record.get('language', ''), words=region.get('words', []), transform=record.get('transform', {}),
        visual_signature=region.get('visual_signature',[]))


def evidence(obs):
    return Evidence(observation_id=obs.id, time=obs.time, image=obs.image, sha256=obs.sha256,
                    region=obs.region, hud_text=obs.original_text).model_dump()


def candidate(event, duration):
    if event.origin == 'computed_group':
        # Cover the full chain, not just the final notification.
        start = max(0, event.uncertainty_interval[0] - 4)
        end = min(duration, event.uncertainty_interval[1] + 6)
    else:
        t = event.action_time if event.action_time is not None else event.notification_time
        start, end = max(0, t - 4), min(duration, t + 6)
    return dict(start=start, end=end, category=event.category,
        reason=('Grupo temporal de eliminações distintas.' if event.origin == 'computed_group' else
                'Notificação específica do HUD acompanhada temporalmente.') + ' Requer revisão humana.',
        confidence=event.confidence.score, uncertain=True, method='combat-v4 / '+event.origin,
        evidence=event.evidence, combat_event=event.model_dump())
