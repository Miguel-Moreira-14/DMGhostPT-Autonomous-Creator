"""Lightweight local measurements. No validation references are imported here."""
import json
import math
import wave
import numpy as np


def audio_signals(path):
    if path is None:
        return [], []
    with wave.open(str(path)) as stream:
        values = np.frombuffer(stream.readframes(stream.getnframes()),dtype='<i2').astype(np.float32)/32768
    step = 1600  # 100 ms
    levels = [20*math.log10(max(float(np.sqrt(np.mean(values[i:i+step]**2))),1e-8))
              for i in range(0,len(values),step)]
    records, selected = [], []
    last = -10
    for i,level in enumerate(levels):
        local = levels[max(0,i-150):min(len(levels),i+151)]
        baseline = float(np.median(local))
        threshold = max(-45, baseline+6)
        transient = level-levels[i-1] if i else 0
        accepted = level > threshold and transient > 3 and i/10-last >= 1
        record = {'time':i/10,'kind':'audio','rms_dbfs':round(level,2),
                  'threshold_dbfs':round(threshold,2),'transient_db':round(transient,2),
                  'accepted':accepted,'detail':'Transiente de energia; não identifica voz nem disparos.'}
        records.append(record)
        if accepted:
            selected.append(record)
            last = i/10
    return selected, records


def visual_signals(path, masks=None):
    frames = np.memmap(path,dtype=np.uint8,mode='r').reshape(-1,180,320)
    # Detect persistent black borders from several distributed frames.
    probe = frames[np.linspace(0,len(frames)-1,min(30,len(frames)),dtype=int)]
    active = np.median(probe.mean(axis=2),axis=0)>8
    rows = np.flatnonzero(active)
    y0,y1 = (int(rows[0]),int(rows[-1]+1)) if len(rows) else (0,180)
    mask = np.zeros((180,320),dtype=bool)
    mask[y0:y1] = True
    for x,y,w,h in masks or []:
        mask[int(y*180):int((y+h)*180),int(x*320):int((x+w)*320)] = False
    records, selected, previous = [], [], None
    for i,frame in enumerate(frames):
        diff = np.abs(frame.astype(np.float32)-previous)/255 if previous is not None else np.zeros((180,320))
        tiles = [float(diff[y:y+30,x:x+40][mask[y:y+30,x:x+40]].mean())
                 for y in range(0,180,30) for x in range(0,320,40)
                 if mask[y:y+30,x:x+40].sum()>100]
        score = float(np.percentile(tiles,80)) if tiles else 0
        history = [r['score'] for r in records[-60:]]
        threshold = max(.035,float(np.median(history))*1.6) if history else .035
        accepted = score > threshold
        record = {'time':i*.5,'kind':'visual','score':score,'threshold':threshold,
                  'accepted':accepted,'detail':'Alteração localizada; significado ainda não confirmado.'}
        records.append(record)
        if accepted:
            selected.append(record)
        previous = frame.astype(np.float32)
    return selected, records, {'active_rows':[y0,y1],'masks':masks or [],'resolution':[320,180],'fps':2}


def select_windows(candidates, signals, duration, budget):
    exploration = max(1,budget//5)
    choices = [(c.get('event_time',(c['start']+c['end'])/2), 3+c['confidence'],c['category']) for c in candidates]
    for s in signals:
        score = min(2,1+(s.get('score',0)/max(s.get('threshold',1),.001))) if s['kind']=='visual' else 1.5
        # Co-occurrence helps selection but does not establish a semantic event.
        score += .5 if any(o['kind']!=s['kind'] and abs(o['time']-s['time'])<1 for o in signals) else 0
        choices.append((s['time'],score,'measured_activity'))
    selected = []
    for t,score,reason in sorted(choices,key=lambda c:c[1],reverse=True):
        if len(selected)>=budget-exploration:
            break
        if not any(abs(t-w['center'])<6 for w in selected):
            selected.append({'center':t,'start':max(0,t-4),'end':min(duration,t+6),'reason':reason,'score':score})
    for i in range(exploration):
        t=duration*(i+.5)/exploration
        if len(selected)<budget:
            selected.append({'center':t,'start':max(0,t-4),'end':min(duration,t+6),'reason':'uniform_exploration','score':0})
    return selected


def speech(segments, duration):
    from .providers import speech_candidates
    import re
    candidates, decisions = [], []
    for segment in segments:
        reason = None
        if segment['no_speech_prob']>.6:
            reason='high_no_speech_probability'
        elif segment['avg_logprob'] < -1:
            reason='low_transcription_probability'
        elif segment['end']-segment['start']>30:
            reason='anomalous_segment_duration'
        found = [] if reason else speech_candidates([segment],duration)
        if not reason and not found and re.search(r'\b(cuidado|porra|caralho|fodeu|what the fuck|holy shit|derrubei|deitei)\b',segment['text'],re.I):
            found = [{'start':max(0,segment['start']-4),'end':min(duration,segment['end']+5),
                      'category':'unusual_reaction','confidence':.35,'uncertain':True,
                      'reason':'Expressão potencialmente reativa na transcrição; fala e contexto por confirmar.',
                      'method':'whisper-base / speech-v3','evidence':[dict(segment,kind='transcript',time=segment['start'],detail=segment['text'])]}]
        decisions.append(dict(segment,accepted=bool(found),rejection=reason or (None if found else 'no_supported_expression')))
        candidates.extend(found)
    return candidates, decisions


def deduplicate(candidates):
    result, decisions = [], []
    for candidate in sorted(candidates,key=lambda c:c['confidence'],reverse=True):
        t=candidate.get('event_time',candidate['evidence'][0].get('time',candidate['start']))
        duplicate=next((c for c in result if c['category']==candidate['category'] and
                        abs(c.get('event_time',c['evidence'][0].get('time',c['start']))-t)<2),None)
        decisions.append({'time':t,'category':candidate['category'],'accepted':duplicate is None,
                          'rejection':'same_category_same_instant' if duplicate else None})
        if duplicate:
            duplicate['evidence'] += [e for e in candidate['evidence'] if e not in duplicate['evidence']]
        else:
            result.append(candidate)
    return sorted(result,key=lambda c:c['start']), decisions
