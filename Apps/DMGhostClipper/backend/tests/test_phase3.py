import json
from threading import Event
import numpy as np
import pytest
from backend.app.analysis import detection_v3 as d, ocr, vision_v3
from backend.app.analysis.routes import AnalysisOptions


def reading(t,text):
    return {'time':t,'image':f'hud-{int(t*2)+1:06}.jpg','regions':[{'name':'state','text':text}]}


def test_ocr_requires_temporal_support_and_suppresses_killcam():
    assert ocr.interpret([reading(10,'ELIMINATED')],100)[0]==[]
    cs,ds=ocr.interpret([reading(10,'ELIMINATED'),reading(10.5,'ELIMINATED')],100)
    assert len(cs)==1 and cs[0]['category']=='kill' and len(cs[0]['evidence'])==2
    cs,ds=ocr.interpret([reading(10,'KILLCAM ELIMINATED'),reading(10.5,'KILLCAM ELIMINATED')],100)
    assert not any(c['category']=='kill' for c in cs)
    assert any(x['rejection']=='opponent_killcam_or_respawn_context' for x in ds)


def test_ocr_separates_states_and_does_not_repeat_persistent_notification():
    records=[reading(t,'KILLCAM KILLED BY') for t in (10,10.5,11,11.5,12,12.5,13,13.5)]
    records += [reading(20,'REDEPLOYING'),reading(20.5,'REDEPLOYING')]
    cs,_=ocr.interpret(records,100)
    assert [c['category'] for c in cs].count('killcam')==1
    assert set(c['category'] for c in cs)=={'killcam','player_death','redeploy'}


def test_special_ocr_labels():
    cs,_=ocr.interpret([reading(10,'DOUBLE KILL'),reading(10.5,'DOUBLE KILL'),
                       reading(30,'SQUAD WIPED'),reading(30.5,'SQUAD WIPED')],100)
    assert {c['category'] for c in cs}=={'multi_kill','team_wipe'}
    assert cs[0]['subtype']=='double_kill'


def test_local_audio_transient_after_quiet_and_loud_sections(tmp_path):
    import wave
    rng=np.random.default_rng(42)
    samples=rng.normal(0,.01,16000*40)
    samples[16000*20:]*=5
    samples[16000*10:16000*10+1600]*=15
    samples[16000*30:16000*30+1600]*=6
    path=tmp_path/'a.wav'
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        f.writeframes((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())
    signals,records=d.audio_signals(path)
    assert len(records)==400
    assert any(abs(s['time']-10)<.2 for s in signals)
    assert any(abs(s['time']-30)<.2 for s in signals)
    assert all(s['detail'].startswith('Transiente') for s in signals)


def test_local_visual_masks_and_uniform_exploration(tmp_path):
    frames=np.full((10,180,320),100,dtype=np.uint8)
    frames[5:,60:90,160:200]=240
    path=tmp_path/'v.gray'; path.write_bytes(frames.tobytes())
    signals,_,_=d.visual_signals(path)
    # A local change is measured without assigning a semantic kill label.
    assert all('category' not in s for s in signals)
    windows=d.select_windows([],signals,100,12)
    assert any(w['reason']=='uniform_exploration' for w in windows)
    assert len(windows)<=12
    masked,_,_=d.visual_signals(path,[[0,0,1,1]])
    assert masked==[]


def test_vision_rejections_are_explicit_and_no_opponent_kills():
    event={'category':'kill','frame_index':1,'confidence':.8,'visual_evidence':'ELIMINATED legível no HUD',
           'hud_text':'ELIMINATED','reason':'Notificação de eliminação','temporal_support':'Mudança de notificação entre imagens.'}
    result,decisions=vision_v3.parse({'perspective':'killcam','events':[event]},[1,2,3],0,5,{})
    assert result==[] and decisions[0]['rejection']=='opponent_killcam_or_spectator'
    result,decisions=vision_v3.parse({'events':[dict(event,confidence=.1)]},[1,2,3],0,5,{})
    assert result==[] and decisions[0]['rejection']=='invalid_or_low_confidence'
    result,decisions=vision_v3.parse({'events':[event]},[1,2,3],0,5,{})
    assert len(result)==1 and result[0]['uncertain']


def test_speech_exclusions_have_reasons():
    segments=[{'start':0,'end':90,'text':'Você','avg_logprob':-.2,'no_speech_prob':.01},
              {'start':100,'end':102,'text':'caralho','avg_logprob':-2,'no_speech_prob':.01}]
    cs,ds=d.speech(segments,200)
    assert cs==[]
    assert [x['rejection'] for x in ds]==['anomalous_segment_duration','low_transcription_probability']


def test_invalid_regions_and_masks_rejected():
    with pytest.raises(ValueError): AnalysisOptions(overlay_masks=[[0,0,2,1]])
    with pytest.raises(ValueError): AnalysisOptions(hud_regions=[dict(name='x',x=.8,y=0,w=.5,h=1)]*2)


def test_dedup_keeps_distinct_events_even_when_clip_contexts_overlap():
    base={'start':5,'end':20,'category':'kill','confidence':.6,'evidence':[{'time':10}]}
    result,decisions=d.deduplicate([base,dict(base,evidence=[{'time':14}])])
    assert len(result)==2


def test_vision_raw_error_is_preserved(tmp_path,monkeypatch):
    class Response:
        status_code=200
        text='{"message":{"content":"invalid-json"}}'
        def raise_for_status(self): pass
        def json(self): return {'message':{'content':'invalid-json'}}
    class Client:
        def __init__(self,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def get(self,*args,**kwargs): return Response()
        def post(self,*args,**kwargs): return Response()
    monkeypatch.setattr(vision_v3.httpx,'Client',Client)
    image=tmp_path/'image.jpg'; image.write_bytes(b'synthetic-not-real-image')
    trace=tmp_path/'trace.json'
    with pytest.raises(ValueError):
        vision_v3.analyse([image]*3,[1,2,3],{'start':0,'end':4},{},True,Event(),trace)
    saved=json.loads(trace.read_text(encoding='utf-8'))
    assert saved['raw_response']['message']['content']=='invalid-json'
    assert saved['errors'] and saved['images'][0]['sha256']


def test_validation_weights_and_evidence_time(tmp_path,monkeypatch):
    import hashlib
    from types import SimpleNamespace
    from backend.app.analysis import validation
    video=tmp_path/'source.mp4'; video.write_bytes(b'synthetic fixture')
    reference={'version':2,'video':{'sha256':hashlib.sha256(video.read_bytes()).hexdigest()},
               'events':[{'id':'R01','time_seconds':10,'category':'multi_kill','subtype':'double_kill','individual_eliminations':2}]}
    ref=tmp_path/'ref.json'; ref.write_text(json.dumps(reference),encoding='utf-8')
    monkeypatch.setattr(validation,'REFERENCE',ref)
    store=SimpleNamespace(root=tmp_path,uploads=tmp_path,get=lambda _: {'stored_name':'source.mp4'})
    engine=SimpleNamespace(store=store)
    candidate={'id':'C','start':0,'end':30,'category':'multi_kill','evidence':[{'time':10,'kind':'ocr','hud_text':'DOUBLE KILL'}]}
    analysis={'id':'A','job_id':'J','summary':{},'candidates':[candidate]}
    review={'candidate_id':'C','reference_id':'R01','verdict':'confirmed','reviewer':'test','evidence_note':'Synthetic test confirmation'}
    report=validation.evaluate_analysis(engine,analysis,reviews=[review])
    assert report['individual_eliminations_confirmed']==2
    candidate['evidence'][0]['time']=20
    report=validation.evaluate_analysis(engine,analysis,reviews=[review])
    assert report['confirmed_true_positives']==0
    assert report['references_with_temporal_candidate']==1
    assert report['references_with_compatible_evidence']==0


def test_diagnostics_paths_and_region_options_api(tmp_path):
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    with TestClient(create_app(tmp_path/'data')) as client:
        engine=client.app.state.analysis
        key=engine.repo.create('synthetic-job',{})
        folder=engine.root/key; folder.mkdir()
        (folder/'vision-0.json').write_text('{"decisions":[]}',encoding='utf-8')
        assert 'vision-0.json' in client.get(f'/api/analyses/{key}/diagnostics').json()['files']
        assert client.get(f'/api/analyses/{key}/diagnostics/vision-0.json').status_code==200
        assert client.get(f'/api/analyses/{key}/diagnostics/secret.json').status_code==404
        assert client.get('/api/analyses/bad/diagnostics').status_code==404
        assert client.post('/api/jobs/unknown/analyses',json={'overlay_masks':[[0,0,2,1]]}).status_code==422
