"""Local Windows OCR adapter and conservative, temporal HUD interpretation."""
import json
import os
import queue
import re
import subprocess
import threading
from pathlib import Path
from .media import Cancelled

DEFAULT_REGIONS = [
    {'name':'notification','x':.72,'y':.10,'w':.28,'h':.23},
    {'name':'center','x':.32,'y':.25,'w':.48,'h':.32},
    {'name':'elimination','x':.34,'y':.69,'w':.48,'h':.19},
    {'name':'state','x':.26,'y':.12,'w':.49,'h':.23},
]
PATTERNS = {
    'killcam': r'\bkill\s*cam\b|\bkilled by\b',
    'respawn': r'\brespawn\b|\brenascer\b',
    'redeploy': r'\bredeploy(?:ing)?\b',
    'enemy_downed': r'\benemy downed\b|\binimigo derrubado\b',
    'kill': r'\beliminated\b|\benemy eliminated\b|\belimination\b|\binimigo eliminado\b',
    'multi_kill': r'\b(?:double|triple|multi|quad)\s*kill\b|\bdupla elimina',
    'team_wipe': r'\b(?:team|squad)\s*wip(?:e|ed)\b|\bequipa eliminada\b',
    'victory': r'\bwarzone victory\b|\bvit[oó]ria\b',
    'player_downed': r'\bhold to give up\b|\bself.revive\b',
    'player_death': r'\byou died\b|\byou were eliminated\b|\bkilled by\b',
    'menu': r'\b(?:find a match|play again|battle pass|matchmaking|searching for a match)\b',
}


class WindowsOCR:
    def __init__(self, language=None):
        script = Path(__file__).resolve().parents[3]/'scripts/windows_ocr.ps1'
        command=['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script)]
        if language: command += ['-LanguageTag', language]
        self.process = subprocess.Popen(command,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.answers = queue.Queue()
        threading.Thread(target=lambda: [self.answers.put(line) for line in self.process.stdout], daemon=True).start()

    def request(self, payload, cancel):
        self.process.stdin.write(json.dumps(payload)+'\n')
        self.process.stdin.flush()
        for _ in range(300):
            if cancel.is_set():
                raise Cancelled()
            try:
                result = json.loads(self.answers.get(timeout=.1))
                if 'error' in result:
                    raise RuntimeError(result['error'])
                return result
            except queue.Empty:
                if self.process.poll() is not None:
                    break
        raise RuntimeError('OCR Windows sem resposta dentro de 30 segundos.')

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        for stream in (self.process.stdin,self.process.stdout):
            stream.close()


def labels(text):
    return [category for category,pattern in PATTERNS.items() if re.search(pattern,text,re.I)]


def interpret(records, duration):
    """Require two nearby readings; never infer own kills during killcam/respawn."""
    candidates, decisions = [], []
    all_hits = [(r, labels('\n'.join(x['text'] for x in r.get('regions', [])))) for r in records]
    last_event = {}
    for r, found in all_hits:
        for category in found:
            if category == 'menu':
                continue
            t = r['time']
            support = [other for other,cats in all_hits if category in cats and 0 < abs(other['time']-t) <= 1.1]
            spectator = any(set(cats) & {'killcam','respawn'} and abs(other['time']-t) <= 3
                            for other,cats in all_hits)
            reason = None
            if not support:
                reason = 'single_reading_without_temporal_support'
            elif category in {'kill','enemy_downed','multi_kill','team_wipe','victory'} and spectator:
                reason = 'opponent_killcam_or_respawn_context'
            elif category in {'kill','enemy_downed'} and set(found) & {'player_death','player_downed'}:
                reason = 'own_player_state_not_enemy_event'
            elif t-last_event.get(category,-999) < 3:
                reason = 'same_notification_within_cooldown'
            last_event[category] = t
            decisions.append({'time':t,'category':category,'accepted':reason is None,'rejection':reason})
            if reason:
                continue
            last_event[category] = t
            evidence = [{'kind':'ocr','time':x['time'],'detail':'Texto OCR local; leitura por confirmar.',
                         'hud_text':'\n'.join(z['text'] for z in x['regions']), 'image':x['image']}
                        for x in [r,support[0]]]
            text = evidence[0]['hud_text']
            candidates.append({'start':max(0,t-4),'end':min(duration,t+6), 'category':category,
                'event_time':t, 'subtype':'double_kill' if category=='multi_kill' and re.search(r'double\s*kill',text,re.I) else None,
                'confidence':.65,'uncertain':True,'method':'windows-ocr / temporal-hud-v3',
                'reason':'Notificação do HUD lida em pelo menos duas amostras próximas. Requer revisão.', 'evidence':evidence})
    return candidates, decisions
