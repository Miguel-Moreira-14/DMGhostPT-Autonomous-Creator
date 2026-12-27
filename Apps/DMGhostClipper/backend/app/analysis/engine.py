import json
import logging
import math
import shutil
from pathlib import Path
from threading import Event, Lock, Thread

from . import media, providers, signals
from .repository import AnalysisRepository, now

log = logging.getLogger(__name__)


def vision_windows(candidates, duration, budget):
    # Half the budget explores uniformly, half follows measured signals or speech.
    selected = []
    for candidate in sorted(candidates, key=lambda x:x['confidence'], reverse=True)[:budget//2]:
        selected.append((candidate['start'], candidate['end']))
    remaining = max(1, budget-len(selected))
    for index in range(remaining):
        center = duration*(index+.5)/remaining
        if not any(start <= center <= end for start,end in selected):
            selected.append((max(0,center-4), min(duration,center+6)))
    return selected[:budget]


class AnalysisEngine:
    def __init__(self, store):
        self.store = store
        self.repo = AnalysisRepository(store)
        self.root = store.root / 'analyses'
        self.root.mkdir(exist_ok=True)
        self.model_dir = Path(__file__).resolve().parents[3] / 'models' / 'faster-whisper-base'
        self.guard = Lock()
        self.worker = None
        self.cancel_event = Event()
        self.active_id = None

    def start(self, job_id, config):
        with self.guard:
            if self.worker and self.worker.is_alive():
                raise ValueError('Já existe uma análise em curso. Aguarda ou cancela-a.')
            job = self.store.get(job_id)
            if not job or job['status'] != 'stored':
                raise ValueError('O vídeo tem de estar validado e guardado.')
            source = self.store.uploads / job['stored_name']
            if not source.is_file():
                raise ValueError('A cópia do vídeo não foi encontrada no armazenamento local.')
            if not job['duration'] or not math.isfinite(job['duration']) or job['duration'] <= 0:
                raise ValueError('Duração do vídeo indisponível. Volta a validar o ficheiro.')
            required = int(job['duration']*40000) + 1024**3
            if config.get('engine_version') in (3,4):
                required = int(job['duration']*1_500_000) + 2*1024**3
            if shutil.disk_usage(self.root).free < required:
                raise ValueError('Espaço insuficiente para amostras e pré-visualizações (reserva mínima: 1 GB).')
            if config.get('engine_version') == 4: self.repo.ensure_v4()
            key = self.repo.create(job_id, config)
            self.cancel_event = Event()
            self.active_id = key
            self.worker = Thread(target=self.run, args=(key,job,config,self.cancel_event), daemon=True,
                                 name='dmghost-analysis')
            self.worker.start()
            return key

    def cancel(self, key):
        with self.guard:
            if self.active_id != key or not self.worker or not self.worker.is_alive():
                return False
            self.cancel_event.set()
            self.repo.update(key, stage='A cancelar; a chamada de visão atual pode demorar até 180 s')
            return True

    def shutdown(self):
        self.cancel_event.set()
        if self.worker:
            self.worker.join(timeout=3)

    def run(self, key, job, config, cancel):
        if config.get('engine_version') == 4:
            from .pipeline_v4 import run
            return run(self, key, job, config, cancel)
        if config.get('engine_version') == 3:
            from .pipeline_v3 import run
            return run(self, key, job, config, cancel)
        folder = self.root/key
        folder.mkdir(exist_ok=True)
        source = self.store.uploads/job['stored_name']
        duration = job['duration']
        warnings = ['Amostragem visual parcial. Confiança é uma pontuação heurística não calibrada, não uma probabilidade de acerto. Todos os candidatos requerem revisão.']
        summary = {'duration':duration, 'vision_windows':[], 'vision_succeeded':0, 'transcription':'not_requested'}
        last_progress = -1

        def update(percent, stage):
            nonlocal last_progress
            if cancel.is_set():
                raise media.Cancelled()
            percent = max(last_progress, min(99, int(percent)))
            if percent != last_progress:
                last_progress = percent
                self.repo.update(key, status='running',progress=percent,stage=stage)

        def warn(message):
            warnings.append(message)
            self.repo.update(key, warnings=warnings)

        try:
            self.repo.update(key, status='running',warnings=warnings)
            visual, audio = media.sample(source,folder,cancel,duration,
                                         lambda p:update(p*.25,'A extrair amostras de vídeo e áudio'))
            candidates, stats = signals.detect_signals(signals.audio_levels(audio), signals.visual_changes(visual), duration)
            summary.update(stats)
            update(27,'Sinais medidos; a verificar modelos locais')
            available = providers.capabilities(self.model_dir)
            if not audio:
                warn('O vídeo não contém uma faixa de áudio; análise apenas visual.')
            if config['transcription'] and audio:
                if available['transcription']:
                    try:
                        transcript = providers.transcribe(audio, folder, self.model_dir, cancel,
                                                          lambda p:update(28+p*27,'A transcrever áudio em CPU/int8'))
                        candidates += providers.speech_candidates(transcript['segments'],duration)
                        summary['transcription'] = {'language':transcript['language'], 'segments':len(transcript['segments'])}
                    except media.Cancelled:
                        raise
                    except Exception as exc:
                        summary['transcription'] = 'failed'
                        warn('Transcrição indisponível nesta execução: '+str(exc)[:700])
                else:
                    warn('Modelo faster-whisper/base ou biblioteca não instalados. Não foi feita análise de fala.')
                    summary['transcription'] = 'unavailable'
            update(55,'A preparar inspeção visual')
            if config['vision']:
                if available['vision']:
                    windows = vision_windows(candidates,duration,config['vision_budget'])
                    errors = 0
                    for index, (start,end) in enumerate(windows):
                        update(56+int(index/max(1,len(windows))*27), f'A inspecionar janela visual {index+1}/{len(windows)}')
                        timestamps = [start, (start+end)/2, max(start,end-.15)]
                        images = []
                        try:
                            for frame_index,timestamp in enumerate(timestamps):
                                image = folder/f'window-{index}-{frame_index}.jpg'
                                media.frame(source,timestamp,image,folder,cancel)
                                images.append(image)
                            detected = providers.analyse_frames(images,timestamps,start,end,config['vision_cpu'],cancel)
                            for item in detected:
                                for evidence in item['evidence']:
                                    evidence['image'] = images[evidence['frame_index']].name
                            candidates += detected
                            summary['vision_succeeded'] += 1
                            summary['vision_windows'].append({'start':start,'end':end,'status':'inspected','timestamps':timestamps})
                        except media.Cancelled:
                            raise
                        except Exception as exc:
                            errors += 1
                            summary['vision_windows'].append({'start':start,'end':end,'status':'failed'})
                            warn(f'Janela visual {index+1} falhou: {str(exc)[:300]}')
                            if errors >= 3:
                                warn('Inspeção visual interrompida após três erros; os restantes resultados são parciais.')
                                break
                else:
                    warn('Gemma 3 4B com capacidade de visão não está disponível no Ollama local. Sem inferência visual; Qwen3:4b não foi usado.')
            update(84,'A organizar candidatos e preparar revisão')
            total_found = len(candidates)
            candidates = signals.deduplicate(candidates)
            summary.update({'raw_candidates':total_found,'candidate_count':len(candidates),
                            'vision_model':providers.VISION_MODEL if summary['vision_succeeded'] else None,
                            'preview_resolution':'960px','vision_mode':'cpu' if config['vision_cpu'] else 'ollama-auto'})
            if total_found > 60:
                warn('Lista limitada aos 60 candidatos de maior pontuação após agregação; não representa todos os acontecimentos.')
            self.repo.update(key,summary=summary)
            for index,candidate in enumerate(candidates):
                update(85+int(index/max(1,len(candidates))*14),f'A preparar pré-visualização {index+1}/{len(candidates)}')
                if candidate['end'] <= candidate['start']:
                    continue
                candidate_id = self.repo.add(key,candidate)
                output = folder/f'{candidate_id}.mp4'
                try:
                    media.preview(source,candidate['start'],candidate['end'],output,folder,cancel)
                    self.repo.preview(candidate_id,output.name)
                except media.Cancelled:
                    raise
                except Exception as exc:
                    self.repo.preview(candidate_id,error=str(exc)[:500])
                    warn('Uma pré-visualização falhou; o candidato e as evidências foram preservados.')
            (folder/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
            self.repo.update(key,status='completed',progress=100,stage='Análise concluída — candidatos por rever',
                             warnings=warnings,summary=summary,finished_at=now())
        except media.Cancelled:
            self.repo.update(key,status='cancelled',stage='Análise cancelada — resultados parciais',summary=summary,
                             warnings=warnings,finished_at=now())
        except Exception as exc:
            log.exception('Falha na análise %s',key)
            self.repo.update(key,status='failed',stage='Falha no processamento',error=str(exc)[:1500],
                             summary=summary,warnings=warnings,finished_at=now())
