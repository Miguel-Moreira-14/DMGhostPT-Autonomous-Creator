"""Phase 3 orchestration; writes only to the new analysis directory and rows."""
import hashlib
import json
import time
from . import media, providers, detection_v3, ocr, vision_v3
from .repository import now


def run(engine, key, job, config, cancel):
    folder=engine.root/key
    folder.mkdir(exist_ok=True)
    source=engine.store.uploads/job['stored_name']
    duration=job['duration']; started=time.monotonic()
    summary={'engine_version':3,'vision_windows':[],'vision_succeeded':0,'timings':{},'config':config}
    warnings=['Confianças não calibradas. Candidatos exigem revisão humana; ausência de deteções não implica ausência de acontecimentos.']
    def save(name,value):
        (folder/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    def update(progress,stage):
        if cancel.is_set(): raise media.Cancelled()
        engine.repo.update(key,status='running',progress=progress,stage=stage,summary=summary,warnings=warnings)
    try:
        update(0,'A verificar o vídeo e extrair amostras locais')
        from pathlib import Path
        summary['code_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}
        with source.open('rb') as stream: summary['source_sha256']=hashlib.file_digest(stream,'sha256').hexdigest()
        # Existing tested audio extraction; the legacy gray file is not used by v3.
        _,audio=media.sample(source,folder,cancel,duration,lambda p:update(int(p*.08),'A extrair áudio'))
        if not audio: warnings.append('O vídeo não contém uma faixa de áudio.')
        gray=folder/'visual-v3.gray'
        media.run_ffmpeg([*media.source_args(source),'-vf','fps=2:start_time=0,scale=320:180,format=gray',
                          '-an','-f','rawvideo',str(gray)],folder,cancel,duration=duration,
                         progress=lambda p:update(8+int(p*5),'A medir alterações localizadas a 2 FPS'))
        v,vr,layout=detection_v3.visual_signals(gray,config.get('overlay_masks',[]))
        a,ar=detection_v3.audio_signals(audio)
        save('visual-signals.json',vr); save('audio-signals.json',ar)
        summary.update(visual_samples=len(vr),audio_blocks=len(ar),visual_signals=len(v),audio_signals=len(a),layout=layout)
        candidates=[]; records=[]
        if config.get('ocr',True):
            worker=None
            try:
                worker=ocr.WindowsOCR(); summary['ocr']=worker.request({'probe':True},cancel)
                if not summary['ocr']['available']: raise RuntimeError('Idioma OCR não disponível.')
                media.run_ffmpeg([*media.source_args(source),'-vf','fps=2:start_time=0,scale=min(1920\\,iw):-2',
                                  '-an','-q:v','3',str(folder/'hud-%06d.jpg')],folder,cancel,duration=duration,
                                 progress=lambda p:update(13+int(p*7),'A extrair HUD com resolução até 1920 px'))
                paths=sorted(folder.glob('hud-*.jpg'))
                regions=config.get('hud_regions') or ocr.DEFAULT_REGIONS
                # Append each reading immediately; cancellation preserves diagnostic evidence.
                with (folder/'ocr.jsonl').open('w',encoding='utf-8') as log:
                    for i,path in enumerate(paths):
                        update(20+int(i/max(1,len(paths))*22),f'A ler HUD {i+1}/{len(paths)}')
                        record=worker.request({'path':str(path.resolve()),'regions':regions},cancel)
                        record.update(time=i*.5,image=path.name)
                        records.append(record); log.write(json.dumps(record,ensure_ascii=False)+'\n'); log.flush()
                detected,decisions=ocr.interpret(records,duration)
                candidates.extend(detected); save('ocr-decisions.json',decisions)
                # 4 FPS burst around a bounded number of actual OCR hints, not validation times.
                hints=[]
                for r in records:
                    cats=ocr.labels('\n'.join(x['text'] for x in r['regions']))
                    if set(cats)-{'menu'} and not any(abs(r['time']-t)<3 for t in hints): hints.append(r['time'])
                for index,t in enumerate(hints[:config.get('burst_budget',12)]):
                    begin=max(0,t-.5)
                    media.run_ffmpeg(['-ss',str(begin),*media.source_args(source),'-t','1.5','-vf','fps=4,scale=min(1920\\,iw):-2',
                                      '-an','-q:v','3',str(folder/f'burst-{index}-%03d.jpg')],folder,cancel)
                    for n,path in enumerate(sorted(folder.glob(f'burst-{index}-*.jpg'))):
                        r=worker.request({'path':str(path.resolve()),'regions':regions},cancel)
                        r.update(time=begin+n*.25,image=path.name); records.append(r)
                save('ocr-all.json',records)
                candidates,decisions=ocr.interpret(sorted(records,key=lambda r:r['time']),duration)
                save('ocr-decisions.json',decisions)
                summary.update(ocr_samples=len(records),ocr_candidates=len(candidates),adaptive_bursts=min(len(hints),config.get('burst_budget',12)))
            except media.Cancelled: raise
            except Exception as exc:
                warnings.append('OCR parcial ou indisponível: '+str(exc)); summary['ocr_error']=str(exc)
            finally:
                if worker: worker.close()
        summary['timings']['sampling_and_ocr']=time.monotonic()-started
        available=providers.capabilities(engine.model_dir)
        if config['transcription'] and audio:
            if available['transcription']:
                try:
                    transcript=providers.transcribe(audio,folder,engine.model_dir,cancel,lambda p:update(43+int(p*12),'A transcrever localmente'))
                    speech,decisions=detection_v3.speech(transcript['segments'],duration)
                    candidates.extend(speech); save('speech-decisions.json',decisions)
                    summary['transcription']={'segments':len(transcript['segments']),'candidates':len(speech)}
                except media.Cancelled: raise
                except Exception as exc: warnings.append('Transcrição indisponível: '+str(exc))
            else: warnings.append('Whisper base não disponível.')
        update(55,'A selecionar momentos com evidências e exploração uniforme')
        reserve=min(config.get('second_pass_budget',2),max(0,config['vision_budget']-2))
        windows=detection_v3.select_windows(candidates,v+a,duration,config['vision_budget']-reserve)
        save('selection.json',windows)
        if config['vision']:
            if available['vision']:
                for index,w in enumerate(windows):
                    update(56+int(index/max(1,len(windows))*27),f'A interpretar janela {index+1}/{len(windows)}')
                    ts=[w['start'],w['center'],max(w['start'],w['end']-.15)]
                    paths=[]
                    for j,t in enumerate(ts):
                        path=folder/f'window-{index}-{j}.jpg'; media.frame(source,t,path,folder,cancel); paths.append(path)
                    # The HUD crop uses source pixels, independently of low-resolution signals.
                    region=(config.get('hud_regions') or ocr.DEFAULT_REGIONS)[1]
                    crop=folder/f'window-{index}-3.jpg'
                    media.run_ffmpeg(['-ss',str(w['center']),*media.source_args(source),'-frames:v','1','-vf',
                        f"crop=iw*{region['w']}:ih*{region['h']}:iw*{region['x']}:ih*{region['y']},scale=1280:-2",'-q:v','2',str(crop)],folder,cancel)
                    paths.append(crop)
                    nearby=[r for r in records if w['start']<=r['time']<=w['end']]
                    relevant=[r for r in nearby if ocr.labels('\n'.join(x['text'] for x in r['regions']))]
                    context={'category_hint':w['reason'],'ocr':[{'time':r['time'],'regions':r['regions']} for r in relevant[:4]],
                             'spectator':any(set(ocr.labels('\n'.join(x['text'] for x in r['regions']))) & {'killcam','respawn'} for r in nearby)}
                    item={**w,'timestamps':ts,'status':'inspected'}
                    try:
                        detected=vision_v3.analyse(paths,ts,w,context,config['vision_cpu'],cancel,folder/f'vision-{index}.json')
                        candidates.extend(detected)
                        summary['vision_succeeded']+=1
                        if not detected and w['reason'] not in {'uniform_exploration','measured_activity','second_pass'} and len(windows)<config['vision_budget']:
                            center=min(duration-.2,w['center']+.75)
                            windows.append({'start':max(0,center-2),'end':min(duration,center+3),'center':center,
                                            'reason':'second_pass','parent_window':index,'score':w['score']})
                    except media.Cancelled: raise
                    except Exception as exc:
                        item['status']='failed'; item['error']=str(exc); warnings.append(f'Janela {index}: {exc}')
                    summary['vision_windows'].append(item)
                save('selection.json',windows)
            else: warnings.append('Gemma 3 4B não disponível; sem interpretação visual.')
        summary['raw_candidates']=len(candidates)
        candidates,decisions=detection_v3.deduplicate(candidates)
        save('dedup-decisions.json',decisions)
        summary['candidate_count']=len(candidates)
        for i,c in enumerate(candidates):
            update(85+int(i/max(1,len(candidates))*14),f'A preparar revisão {i+1}/{len(candidates)}')
            cid=engine.repo.add(key,c)
            try:
                media.preview(source,c['start'],c['end'],folder/f'{cid}.mp4',folder,cancel)
                engine.repo.preview(cid,f'{cid}.mp4')
            except media.Cancelled: raise
            except Exception as exc: engine.repo.preview(cid,error=str(exc))
        with source.open('rb') as stream: summary['source_sha256_after']=hashlib.file_digest(stream,'sha256').hexdigest()
        if summary['source_sha256'] != summary['source_sha256_after']: raise RuntimeError('A integridade do vídeo mudou durante a execução.')
        summary['timings']['total']=time.monotonic()-started
        save('summary.json',summary)
        engine.repo.update(key,status='completed',progress=100,stage='Fase 3 concluída — candidatos por rever',
                           summary=summary,warnings=warnings,finished_at=now())
    except media.Cancelled:
        save('summary.json',summary)
        engine.repo.update(key,status='cancelled',stage='Cancelada — diagnóstico parcial preservado',summary=summary,finished_at=now())
    except Exception as exc:
        save('summary.json',summary)
        engine.repo.update(key,status='failed',stage='Falha na Fase 3',error=str(exc),summary=summary,warnings=warnings,finished_at=now())
