"""HUD notification tracking and stratified scheduling; no validation inputs."""
import re
from .combat_events import CombatEvent, Confidence, identifier, evidence

PATTERNS = {
    'kill': r'\b(?:ELIMINATED|ELIMINATION|INIMIGO ELIMINADO)\b',
    'double_kill': r'\b(?:DOUBLE\s+KILL|DUPLA ELIMINA[ÇC][ÃA]O)\b',
    'triple_kill': r'\b(?:TRIPLE\s+KILL|TRIPLA ELIMINA[ÇC][ÃA]O)\b',
    'team_wipe': r'\b(?:SQUAD\s+WIP(?:E|ED)|TEAM\s+WIP(?:E|ED)|EQUIPA ELIMINADA)\b',
}
STATES = r'\b(?:KILL\s*CAM|KILLED BY|YOU DIED|YOU WERE ELIMINATED|RESPAWN|REDEPLOYING|SPECTATING|PLAY AGAIN)\b'
NEGATIVE = r'\b(?:ASSIST|ASSISTÊNCIA|YOU WERE ELIMINATED|KILLED BY)\b'


def labels(text, patterns=None):
    return [k for k,p in (patterns or PATTERNS).items() if re.search(p,text,re.I)]


def context_intervals(observations):
    """Keep measured state intervals; never extrapolate across an entire match."""
    points = sorted(set(o.time for o in observations if re.search(STATES,o.normalized_text)))
    intervals=[]
    for t in points:
        if intervals and t-intervals[-1][1] <= 2:
            intervals[-1][1]=t
        else: intervals.append([t,t])
    return [(max(0,a-.5), b+.75) for a,b in intervals]


def victim(text):
    match=re.search(r'\bELIMINATED\s*:\s*([\w#\[\].-]{3,40})\b',text,re.I)
    return match[1].upper() if match else None


def track_notifications(observations, duration, patterns=None):
    """Track each region/content episode, including explicit disappearance.

    Extra crop readings may support text but never create temporal independence.
    Unknown identities remain visibly ambiguous, rather than fabricating victims.
    """
    observations=sorted(observations,key=lambda o:(o.time,o.region,o.id))
    boundaries=context_intervals(observations)
    tracks=[]; active={}; decisions=[]
    for obs in observations:
        found=labels(obs.normalized_text,patterns)
        if not obs.transform:
            for key in list(active):
                # One missing 2-FPS reading may be an OCR dropout. A gap >1.1s
                # breaks the episode; distinct legible victims always break it.
                if key[0]==obs.region and key[1] not in found and obs.time-active[key]['last']>1.1:
                    del active[key]
        for category in found:
            key=(obs.region,category); identity=victim(obs.normalized_text)
            old=active.get(key)
            same=old is not None and obs.time-old['last']<=1.1 and old['victim']==identity
            if same:
                old['observations'].append(obs);old['last']=obs.time
            else:
                old={'category':category,'victim':identity,'observations':[obs],'last':obs.time}
                tracks.append(old);active[key]=old
    events=[]
    for track in tracks:
        obs=track['observations'];first=obs[0];cat=track['category']; t=first.time
        times=sorted(set(o.time for o in obs))
        supported=any(0<b-a<=1.1 for a,b in zip(times,times[1:]))
        blocked=any(a<=o.time<=b for o in obs for a,b in boundaries)
        own_region=first.region in {'elimination','center','notification'}
        negative=any(re.search(NEGATIVE,o.normalized_text) for o in obs)
        reason=('context_not_own_gameplay' if blocked else 'assist_or_own_death' if negative else
                'unsupported_hud_region' if not own_region else 'single_or_discontinuous_reading' if not supported else None)
        decisions.append(dict(observation_ids=[o.id for o in obs], category=cat,time=t,
                              accepted=reason is None,rejection=reason))
        if reason: continue
        # A timestamp of a HUD message is not a measured action timestamp.
        event=CombatEvent(id=identifier('event',cat,first.id),category=cat,
            notification_time=t, uncertainty_interval=(max(0,t-.5),t+.5),
            victim=track['victim'],observation_ids=[o.id for o in obs],evidence=[evidence(o) for o in obs],
            confidence=Confidence(level='moderate',score=.55,components={'temporal_support':True,
                'recognized_region':True,'victim_identified':bool(track['victim']),'action_localized':False},
                reasons=['Texto específico persistente numa região HUD configurada.']),
            complete=cat not in {'double_kill','triple_kill'},
            combat_id=identifier('segment',sum(b<t for a,b in boundaries)))
        if not track['victim'] and cat=='kill':
            event.conflicts.append('Vítima ilegível; notificações iguais podem ocultar eliminações distintas.')
        signatures=[o.visual_signature for o in obs if o.visual_signature]
        if len(signatures)>1:
            delta=max(sum(abs(a-b) for a,b in zip(signatures[0],s))/len(s) for s in signatures[1:])
            event.confidence.components['regional_visual_change']=round(delta,4)
            if delta>.15 and not track['victim']:
                event.conflicts.append('Região mudou durante a notificação; identidade de eventos adicional incerta.')
        events.append(event)
    return events,decisions,boundaries


def detect_squad_wipes(events):
    """Only tracked explicit HUD notifications; kill counts never imply a wipe."""
    return [e for e in events if e.category=='team_wipe' and any(
        re.search(PATTERNS['team_wipe'],x.get('hud_text',''),re.I) for x in e.evidence)]


def select_windows(hints, duration, budget=16, reserve=2, strata=5, exploration_slots=None):
    if duration<=0 or budget<1: return [],{'excluded':[],'strata':[],'budget':budget,'reserved':0}
    reserve=min(reserve,max(0,budget-2)); usable=budget-reserve
    exploration=min(4,max(1,round(usable*2/7))) if exploration_slots is None else min(usable,max(0,exploration_slots))
    priority=max(0,usable-exploration); strata=min(strata,max(1,priority))
    buckets=[[] for _ in range(strata)];excluded=[];selected=[]
    for hint in hints:
        t=max(0,min(duration-.001,hint['time']))
        buckets[min(strata-1,int(t/duration*strata))].append(dict(hint,time=t))
    for bucket in buckets: bucket.sort(key=lambda h:(-h.get('score',0),h['time']))
    def add(h,reason):
        if any(abs(h['time']-w['center'])<2 for w in selected):
            excluded.append(dict(h,exclusion='covered_transition'));return False
        t=h['time']; selected.append(dict(center=t,start=max(0,t-1),end=min(duration,t+1.5),
            reason=reason,region=h.get('region','center'),score=h.get('score',0),
            observation_ids=h.get('observation_ids',[])));return True
    while len(selected)<priority and any(buckets):
        for bucket in buckets:
            if len(selected)>=priority: break
            while bucket:
                if add(bucket.pop(0),'stratified_evidence'): break
    for bucket in buckets:
        excluded.extend(dict(h,exclusion='priority_budget_exhausted') for h in bucket)
    # Fill unused priority with exploration: farthest from already selected centres.
    grid=[duration*(i+.5)/max(usable*4,1) for i in range(max(usable*4,1))]
    while len(selected)<usable and grid:
        t=max(grid,key=lambda x:min([abs(x-w['center']) for w in selected] or [duration]))
        grid.remove(t);add({'time':t},'uniform_exploration')
    coverage=[{'start':duration*i/strata,'end':duration*(i+1)/strata,
               'windows':sum(duration*i/strata<=w['center']<duration*(i+1)/strata for w in selected)} for i in range(strata)]
    return selected,dict(excluded=excluded,strata=coverage,budget=budget,reserved=reserve,
                          selected=len(selected),coverage_is_partial=True)


def burst_hints(observations,duration,budget,patterns=None):
    hints=observation_hints(observations,patterns)
    windows,report=select_windows(hints,duration,budget,reserve=0,exploration_slots=0)
    # Exploration is for Gemma, not additional OCR transformations without a hint.
    return [w for w in windows if w['reason']=='stratified_evidence'],report


def observation_hints(observations,patterns=None):
    from difflib import SequenceMatcher
    hints=[];episodes={}
    for o in sorted(observations,key=lambda item:(item.time,item.region,item.id)):
        # State/menu regions establish context, never a combat-notification hint.
        if o.region not in {'notification','center','elimination'}:continue
        cats=labels(o.normalized_text,patterns)
        words=re.findall(r'[A-Z]{4,}',o.normalized_text)
        rare_words=[target for target in ['SQUAD','DOUBLE','TRIPLE','WIPED'] if any(SequenceMatcher(None,word,target).ratio()>=.8 for word in words)]
        rare=bool(rare_words)
        partial=any(word.startswith('ELIMIN') for word in words)
        if cats or rare or partial:
            kind=('team_wipe' if any(w in rare_words for w in ['SQUAD','WIPED']) else
                  'double_kill' if 'DOUBLE' in rare_words else 'triple_kill' if 'TRIPLE' in rare_words else 'kill')
            key=(o.region,kind,victim(o.normalized_text))
            episode=episodes.get(key)
            if episode and o.time-episode['last_time']<=1.1:
                episode['last_time']=o.time
                episode['observation_ids'].append(o.id)
                episode['score']=max(episode['score'],5 if rare else 3 if cats else 2)
            else:
                episode=dict(time=o.time,last_time=o.time,region=o.region,score=5 if rare else 3 if cats else 2,
                    observation_ids=[o.id],hint_only=not bool(cats),notification_kind=kind)
                hints.append(episode);episodes[key]=episode
    return hints
