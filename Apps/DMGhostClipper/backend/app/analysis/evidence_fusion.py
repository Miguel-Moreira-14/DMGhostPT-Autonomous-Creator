"""Conservative fusion: correlated readings do not become independent votes."""
from .combat_events import Confidence


def fuse(events, visual_findings):
    result=[]; decisions=[]
    for event in sorted(events,key=lambda e:e.notification_time):
        # Merge same notification observed in overlapping HUD regions, not different victims.
        duplicate=next((x for x in result if x.category==event.category and
            abs(x.notification_time-event.notification_time)<=.75 and
            x.victim==event.victim and x.evidence[0]['region']!=event.evidence[0]['region']),None)
        if duplicate:
            duplicate.evidence.extend(e for e in event.evidence if e['observation_id'] not in duplicate.observation_ids)
            duplicate.observation_ids=list(dict.fromkeys(duplicate.observation_ids+event.observation_ids))
            decisions.append({'event_id':event.id,'merged_into':duplicate.id,'reason':'same_notification_across_regions'})
            continue
        result.append(event)
    for event in result:
        matches=[f for f in visual_findings if abs(f['time']-event.notification_time)<=2]
        for f in matches:
            if f.get('contradiction'): event.conflicts.append('Modelo: '+f['contradiction'])
            if f['perspective'] in {'killcam','spectator','own_death'}:
                event.conflicts.append('Modelo visual indica '+f['perspective']+'; atribuição contraditória.')
            elif f.get('attributed_to_player') is False:
                event.conflicts.append('Modelo visual não atribui a eliminação ao jogador; atribuição contraditória.')
            elif f['perspective']=='unknown':
                event.conflicts.append('Perspetiva visual desconhecida; atribuição por verificar.')
            if f['category']==event.category:
                event.evidence.append(f['evidence'])
        conflicting=any('contraditória' in c for c in event.conflicts)
        corroborated=any(f['category']==event.category and f['perspective']=='own_gameplay' and
                         f.get('attributed_to_player') is True and f['legible'] for f in matches)
        event.confidence=Confidence(level='weak' if conflicting else 'moderate',score=.25 if conflicting else .6,
            components={'persistent_hud':True,'visual_agreement':corroborated,'independent_modalities':False,
                        'attribution_conflict':conflicting,'victim_identified':bool(event.victim)},
            reasons=['OCR e Gemma observam o mesmo HUD; não são votos independentes.',
                     'Momento da ação não localizado; timestamp da notificação preservado.'])
        # Strong is reserved for an attributable, independently localized action.
        if event.action_time is not None and corroborated and not event.conflicts:
            event.confidence.level='strong';event.confidence.score=.8
        decisions.append({'event_id':event.id,'confidence':event.confidence.model_dump(),'conflicts':event.conflicts})
    # Uncorroborated model suggestions are traceable exclusions, never new kills.
    for f in visual_findings:
        if not any(f['category']==e.category and abs(f['time']-e.notification_time)<=2 for e in result):
            decisions.append({'finding':f,'reason':'model_only_no_tracked_hud_event','accepted':False})
    return result,decisions
