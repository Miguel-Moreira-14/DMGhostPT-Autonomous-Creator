"""Measured signals are evidence of activity, not proof of game events."""
import math
import statistics
import wave
from array import array


def audio_levels(path):
    if path is None:
        return []
    levels = []
    with wave.open(str(path), 'rb') as stream:
        rate = stream.getframerate()
        while raw := stream.readframes(rate):
            samples = array('h', raw)
            rms = math.sqrt(sum(x*x for x in samples) / max(1, len(samples))) / 32768
            levels.append(20 * math.log10(max(rms, 1e-8)))
    return levels


def visual_changes(path):
    result, previous = [], None
    with path.open('rb') as stream:
        while current := stream.read(64 * 36):
            if len(current) != 64 * 36:
                break
            result.append(0 if previous is None else sum(abs(a-b) for a,b in zip(current, previous)) / (len(current)*255))
            previous = current
    return result


def threshold(values, absolute, delta):
    if not values:
        return absolute
    median = statistics.median(values)
    mad = statistics.median(abs(x-median) for x in values)
    return max(absolute, median + max(delta, 3 * mad))


def detect_signals(audio, visual, duration):
    observations = []
    audio_threshold = threshold(audio, -24, 8)
    visual_threshold = threshold(visual, .18, .07)
    for second, value in enumerate(audio):
        if value > audio_threshold:
            observations.append({'time': float(second), 'kind':'audio', 'rms_dbfs':round(value,2),
                                 'threshold_dbfs':round(audio_threshold,2),
                                 'detail':'Energia de áudio acima do limiar adaptativo; origem não identificada.'})
    for index, value in enumerate(visual):
        if value > visual_threshold:
            observations.append({'time':float(index*2), 'kind':'visual', 'difference':round(value,4),
                                 'threshold':round(visual_threshold,4),
                                 'detail':'Mudança visual entre amostras de 2 s; pode ser movimento, corte ou menu.'})
    observations.sort(key=lambda e:e['time'])
    groups = []
    for evidence in observations:
        if groups and evidence['time']-groups[-1][-1]['time'] <= 6 and evidence['time']-groups[-1][0]['time'] <= 18:
            groups[-1].append(evidence)
        else:
            groups.append([evidence])
    candidates = []
    for group in groups:
        kinds = {e['kind'] for e in group}
        mixed = len(kinds) > 1
        category = 'audiovisual_activity' if mixed else 'audio_peak' if 'audio' in kinds else 'visual_activity'
        candidates.append({'start':max(0,group[0]['time']-4), 'end':min(duration,group[-1]['time']+6),
                           'category':category, 'reason':('Picos de áudio e alteração visual coincidem.' if mixed else group[0]['detail']) + ' Acontecimento incerto; requer revisão.',
                           'confidence': .4 if mixed else .25, 'uncertain':True,
                           'method':'signal-fusion-v1 / FFmpeg CPU', 'evidence':group})
    return candidates, {'audio_threshold_dbfs':audio_threshold, 'visual_threshold':visual_threshold,
                        'audio_seconds':len(audio), 'visual_samples':len(visual), 'visual_interval_seconds':2}


def deduplicate(candidates, limit=60):
    """Keep higher evidence priority, merge only same-category overlapping windows."""
    result = []
    for candidate in sorted(candidates, key=lambda x:x['confidence'], reverse=True):
        same = next((item for item in result if item['category']==candidate['category'] and
                     min(item['end'],candidate['end'])-max(item['start'],candidate['start']) > 0 and
                     max(item['end'],candidate['end'])-min(item['start'],candidate['start']) <= 30), None)
        if same:
            same['start'] = min(same['start'], candidate['start'])
            same['end'] = max(same['end'], candidate['end'])
            same['evidence'] += [e for e in candidate['evidence'] if e not in same['evidence']]
        else:
            result.append(dict(candidate, evidence=list(candidate['evidence'])))
    return sorted(result[:limit], key=lambda x:x['start'])
