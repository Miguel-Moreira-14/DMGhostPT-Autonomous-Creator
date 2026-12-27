"""Independent v4 execution; all generated artefacts belong to a new run."""
import hashlib
import json
import time
import subprocess
import imageio_ffmpeg
from pathlib import Path
import httpx
from . import media, providers, ocr, detection_v3, detection_v4, vision_v4
from .combat_events import observation, candidate
from .multikill_detector import (
    KILL_SEQUENCE_GAP_SECONDS,
    group_kills,
    clip_events_for_sequences,
)
from .evidence_fusion import fuse
from .repository import now
from .resources_v4 import ResourceMonitor


def regional_signatures(path,regions):
    import av
    import numpy as np
    with av.open(str(path)) as stream:
        pixels=next(stream.decode(video=0)).to_ndarray(format='gray')
    height,width=pixels.shape
    result={}
    for region in regions:
        crop=pixels[int(region['y']*height):max(int((region['y']+region['h'])*height),int(region['y']*height)+1),
                    int(region['x']*width):max(int((region['x']+region['w'])*width),int(region['x']*width)+1)]
        result[region['name']]=(crop[np.linspace(0,crop.shape[0]-1,8,dtype=int)[:,None],np.linspace(0,crop.shape[1]-1,8,dtype=int)[None,:]]/255).round(3).flatten().tolist()
    return result


def select_decoder(source,mode,folder,cancel):
    if mode!='auto':return None,{'requested':mode,'selected':'cpu'}
    import av
    with av.open(str(source)) as stream:
        is_av1=stream.streams.video[0].codec_context.codec.id==av.codec.Codec('av1','r').id
    if not is_av1:return None,{'requested':mode,'selected':'cpu','reason':'non_av1'}
    try:
        media.run_ffmpeg([*media.source_args(source,'av1_amf'),'-t','1','-vf','fps=2,scale=320:180,format=gray','-an','-f','null','-'],folder,cancel,timeout=20)
        return 'av1_amf',{'requested':mode,'selected':'av1_amf','probe':'one-second source decode with scale filter succeeded'}
    except media.Cancelled:raise
    except Exception as exc:return None,{'requested':mode,'selected':'cpu','fallback_reason':str(exc)}


def run(engine,key,job,config,cancel):
    folder=engine.root/key;folder.mkdir(exist_ok=True)
    source=engine.store.uploads/job['stored_name'];duration=job['duration'];began=time.monotonic()
    summary={'engine_version':4,'config':config,'timings':{},'vision_windows':[],'vision_calls':0}
    warnings=['Resultados candidatos; confiança heurística, sem probabilidade calibrada.']
    monitor=ResourceMonitor();monitor.start();worker=None;observations=[]
    def save(name,value): (folder/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    def update(p,stage):
        if cancel.is_set(): raise media.Cancelled()
        engine.repo.update(key,status='running',progress=min(99,p),stage=stage,summary=summary,warnings=warnings)
    status='failed';error=None
    try:
        engine.repo.ensure_v4()
        summary['code_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}
        with source.open('rb') as f: summary['source_sha256']=hashlib.file_digest(f,'sha256').hexdigest()
        update(1,'V4 — amostragem visual e áudio local')
        decoder,summary['video_decoder']=select_decoder(source,config.get('video_decoder','cpu'),folder,cancel)
        def source_args(): return media.source_args(source,decoder)
        gray=folder/'visual-v4.gray';audio=folder/'audio.wav'
        media.run_ffmpeg([*source_args(),'-vf','fps=2:start_time=0,scale=320:180,format=gray','-an','-f','rawvideo',str(gray)],folder,cancel)
        try:
            media.run_ffmpeg([*media.source_args(source),'-map','0:a:0','-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(audio)],folder,cancel)
        except media.Cancelled: raise
        except media.MediaError: audio=None;warnings.append('Áudio indisponível; análise visual mantida.')
        visual,vr,layout=detection_v3.visual_signals(gray,config.get('overlay_masks',[]))
        acoustic,ar=detection_v3.audio_signals(audio)
        save('visual-signals.json',vr);save('audio-signals.json',ar)
        summary.update(visual_samples=len(vr),audio_blocks=len(ar),layout=layout)
        regions=config.get('hud_regions') or ocr.DEFAULT_REGIONS
        records=[];patterns=config.get('hud_patterns') or detection_v4.PATTERNS
        if config.get('ocr',True):
            try:
                worker=ocr.WindowsOCR(language=config.get('ocr_language','en-US'))
                summary['ocr']=worker.request({'probe':True},cancel)
                if summary['ocr'].get('fallback'): warnings.append(summary['ocr']['fallback'])
                if not summary['ocr']['available']: raise RuntimeError('Motor OCR local indisponível.')
                media.run_ffmpeg([*source_args(),'-vf','fps=2:start_time=0,scale=min(1920\\,iw):-2','-an','-q:v','3',str(folder/'hud-%06d.jpg')],folder,cancel)
                paths=sorted(folder.glob('hud-*.jpg'))
                with (folder/'ocr.jsonl').open('w',encoding='utf-8') as journal:
                    for i,path in enumerate(paths):
                        if i%10==0:update(10+int(i/len(paths)*30),f'V4 — OCR {i+1}/{len(paths)}')
                        record=worker.request({'path':str(path.resolve()),'regions':regions,'details':True},cancel)
                        record.update(time=i*.5,image=path.name);records.append(record)
                        signatures=regional_signatures(path,regions)
                        for region in record['regions']:region['visual_signature']=signatures.get(region['name'],[])
                        digest=hashlib.sha256(path.read_bytes()).hexdigest()
                        observations.extend(observation(record,r,digest) for r in record['regions'])
                        journal.write(json.dumps(record,ensure_ascii=False)+'\n');journal.flush()
                bursts,burst_report=detection_v4.burst_hints(observations,duration,config.get('burst_budget',12),patterns)
                save('burst-selection.json',burst_report)
                for index,w in enumerate(bursts):
                    update(41,f'V4 — rajada regional {index+1}/{len(bursts)}')
                    begin=max(0,w['center']-.5)
                    media.run_ffmpeg(['-ss',str(begin),*source_args(),'-t','1.5','-vf','fps=4,scale=min(1920\\,iw):-2','-an','-q:v','3',str(folder/f'burst-{index}-%03d.jpg')],folder,cancel)
                    region=next((r for r in regions if r['name']==w['region']),regions[1])
                    for n,path in enumerate(sorted(folder.glob(f'burst-{index}-*.jpg'))):
                        # One targeted contrast/upscale variant per burst frame, never all full-video frames.
                        crop=folder/f'crop-{index}-{n}.jpg'
                        media.run_ffmpeg([*media.source_args(path),'-frames:v','1','-vf',
                            f"crop=iw*{region['w']}:ih*{region['h']}:iw*{region['x']}:ih*{region['y']},scale=1280:-2,eq=contrast=1.15",str(crop)],folder,cancel)
                        record=worker.request({'path':str(crop.resolve()),'regions':[dict(name=region['name'],x=0,y=0,w=1,h=1)],'details':True},cancel)
                        record.update(time=begin+n*.25,image=crop.name,transform={'crop':region,'width':1280,'contrast':1.15})
                        records.append(record);digest=hashlib.sha256(crop.read_bytes()).hexdigest()
                        observations.extend(observation(record,r,digest) for r in record['regions'])
                summary['adaptive_bursts']=len(bursts)
            except media.Cancelled: raise
            except Exception as exc:warnings.append('OCR parcial/indisponível: '+str(exc));summary['ocr_error']=str(exc)
        if worker:worker.close();worker=None
        engine.repo.save_observations(key,observations)
        save('observations.json',[o.model_dump() for o in observations]);save('ocr-all.json',records)
        summary['ocr_samples']=len(records);summary['timings']['sampling_ocr']=time.monotonic()-began
        stage_started=time.monotonic()
        events,decisions,boundaries=detection_v4.track_notifications(observations,duration,patterns)
        save('ocr-decisions.json',decisions);save('state-intervals.json',boundaries)
        summary['timings']['hud_interpretation']=time.monotonic()-stage_started
        stage_started=time.monotonic()
        # Speech only supplies context; it cannot create a semantic combat event.
        if config.get('transcription') and audio and providers.capabilities(engine.model_dir)['transcription']:
            update(45,'V4 — transcrição complementar')
            try:
                transcript=providers.transcribe(audio,folder,engine.model_dir,cancel,lambda p:None)
                _,speech_decisions=detection_v3.speech(transcript['segments'],duration);save('speech-decisions.json',speech_decisions)
            except media.Cancelled:raise
            except Exception as exc:warnings.append('Transcrição: '+str(exc))
        summary['timings']['transcription']=time.monotonic()-stage_started
        stage_started=time.monotonic()
        hints=[dict(time=e.notification_time,score=3,region=e.evidence[0]['region'],observation_ids=e.observation_ids) for e in events]
        hints+=detection_v4.observation_hints(observations,patterns)
        hints += [dict(time=s['time'],score=1,region='center') for s in visual+acoustic]
        windows,selection=detection_v4.select_windows(hints,duration,config['vision_budget'],config.get('second_pass_budget',2))
        selection['planned_windows']=list(windows)
        save('selection.json',selection)
        summary['timings']['selection']=time.monotonic()-stage_started
        stage_started=time.monotonic()
        findings=[];retries=[]
        available=providers.capabilities(engine.model_dir)
        if config['vision'] and available['vision']:
            initial=len(windows)
            for index,w in enumerate(windows):
                update(55+int(index/config['vision_budget']*28),f'V4 — visão {index+1}/{config["vision_budget"]}')
                item=dict(w,status='failed');paths=[]
                try:
                    ts=[max(0,w['center']-.5),w['center'],min(duration-.05,w['center']+.5)]
                    for n,t in enumerate(ts):
                        path=folder/f'window-{index}-{n}.jpg';media.frame(source,t,path,folder,cancel,decoder=decoder);paths.append(path)
                    region=next((r for r in regions if r['name']==w['region']),regions[1])
                    crop=folder/f'window-{index}-3.jpg'
                    media.run_ffmpeg([*media.source_args(paths[1]),'-frames:v','1','-vf',f"crop=iw*{region['w']}:ih*{region['h']}:iw*{region['x']}:ih*{region['y']},scale=1280:-2",str(crop)],folder,cancel)
                    paths.append(crop);ts.append(ts[1]);item['timestamps']=ts
                    summary['vision_calls']+=1
                    found=vision_v4.analyse(paths,ts,w,config['vision_cpu'],cancel,folder/f'vision-{index}.json')
                    findings.extend(found);item['status']='inspected'
                    if not found and w['reason']=='stratified_evidence': retries.append(w)
                except media.Cancelled:raise
                except Exception as exc:
                    item['error']=str(exc);warnings.append(f'Janela {index}: {exc}')
                    save(f'window-error-{index}.json',item)
                summary['vision_windows'].append(item)
                # Reserve retries only after every primary stratum has been inspected.
                if index==initial-1:
                    for retry in retries[:selection['reserved']]:
                        windows.append(dict(retry,center=min(duration-.05,retry['center']+.75),reason='second_pass'))
                try:
                    with httpx.Client(timeout=3,trust_env=False) as client:summary['ollama_allocation']=client.get(providers.OLLAMA+'/api/ps').json()
                except Exception:pass
        elif config['vision']:warnings.append('Gemma indisponível; mantidas apenas evidências OCR.')
        summary['timings']['vision_and_frame_extraction']=time.monotonic()-stage_started
        selection.update(windows=summary['vision_windows'],consumed=summary['vision_calls'],unused=config['vision_budget']-summary['vision_calls'])
        save('selection.json',selection)
        stage_started=time.monotonic()
        events,fusion=fuse(events,findings);save('fusion-decisions.json',fusion)
        groups=group_kills(
            events,
            boundaries=boundaries,
            max_gap=KILL_SEQUENCE_GAP_SECONDS,
        )
        all_events=list(events)+list(groups)
        clip_events=clip_events_for_sequences(events,groups)
        engine.repo.save_combat_events(key,all_events)
        grouped_kill_count=len({
            child_id for group in groups for child_id in group.child_ids
        })
        summary.update(
            event_count=len(events),
            kill_count=sum(e.category=='kill' for e in events),
            individual_kill_count=sum(e.category=='kill' for e in events),
            group_count=len(groups),
            sequence_count=len(groups),
            grouped_kill_count=grouped_kill_count,
            candidate_count=len(clip_events),
            clip_count=len(clip_events),
        )
        save('combat-events.json',[e.model_dump() for e in all_events])
        save('clip-events.json',[e.model_dump() for e in clip_events])
        summary['timings']['fusion_and_grouping']=time.monotonic()-stage_started
        stage_started=time.monotonic()
        for i,event in enumerate(clip_events):
            update(85+int(i/max(1,len(clip_events))*14),f'V4 — pré-visualização {i+1}/{len(clip_events)}')
            c=candidate(event,duration);cid=engine.repo.add(key,c)
            try:media.preview(source,c['start'],c['end'],folder/f'{cid}.mp4',folder,cancel,decoder=decoder);engine.repo.preview(cid,f'{cid}.mp4')
            except media.Cancelled:raise
            except Exception as exc:engine.repo.preview(cid,error=str(exc))
        summary['timings']['previews_and_persistence']=time.monotonic()-stage_started
        status='completed'
    except media.Cancelled:status='cancelled'
    except Exception as exc:error=str(exc);warnings.append(error)
    finally:
        if worker:worker.close()
        if observations:
            engine.repo.save_observations(key,observations)
            save('observations.json',[o.model_dump() for o in observations])
        with source.open('rb') as f:summary['source_sha256_after']=hashlib.file_digest(f,'sha256').hexdigest()
        if summary.get('source_sha256') and summary['source_sha256_after']!=summary['source_sha256']:
            status='failed';error='Integridade do vídeo alterada.'
        summary['resources']=monitor.finish();summary['disk_bytes']=sum(p.stat().st_size for p in folder.rglob('*') if p.is_file())
        summary['timings']['total']=time.monotonic()-began
        save('summary.json',summary)
        engine.repo.update(key,status=status,progress=100 if status=='completed' else 0,
            stage='V4 concluída — candidatos por rever' if status=='completed' else 'V4 '+status,
            summary=summary,warnings=warnings,error=error,finished_at=now())
