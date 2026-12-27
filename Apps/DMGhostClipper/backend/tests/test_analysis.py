import json
import subprocess
import time
from threading import Event

import imageio_ffmpeg
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.analysis import signals, providers, media
from backend.app.analysis.engine import vision_windows


def test_silence_and_static_video_produce_no_candidates():
    candidates, summary = signals.detect_signals([-160]*100, [0]*50, 100)
    assert candidates == []
    assert summary['visual_samples'] == 50


def test_activity_is_never_labelled_a_kill_and_boundaries_are_valid():
    audio = [-50]*40
    audio[1] = -10
    visual = [0]*20
    visual[1] = .8
    candidates, _ = signals.detect_signals(audio, visual, 40)
    assert len(candidates) == 1
    assert candidates[0]['category'] == 'audiovisual_activity'
    assert candidates[0]['uncertain'] and candidates[0]['confidence'] < .5
    assert 0 <= candidates[0]['start'] < candidates[0]['end'] <= 40
    assert candidates[0]['evidence'][0]['rms_dbfs'] == -10


def test_deduplication_does_not_merge_different_events():
    base = dict(start=10,end=20,confidence=.4,category='audio_peak',evidence=[{'time':12}])
    duplicate = dict(base,start=12,end=23)
    other = dict(base,category='kill')
    result = signals.deduplicate([base,duplicate,other])
    assert len(result)==2
    assert next(c for c in result if c['category']=='audio_peak')['end']==23


def test_vision_requires_evidence_and_hud_text():
    event = {'category':'kill','frame_index':1,'confidence':.9,'reason':'Leitura do HUD',
             'visual_evidence':'Uma arma aponta para um adversário.','hud_text':''}
    assert providers.parse_visual({'events':[event]},[10,15,19],10,20)==[]
    event['hud_text']='ELIMINATED'
    result=providers.parse_visual({'events':[event]},[10,15,19],10,20)
    assert result[0]['confidence']==.75 and result[0]['uncertain']
    assert result[0]['evidence'][0]['time']==15
    for field,value in [('frame_index',99),('confidence',float('nan')),('category','invented'),('visual_evidence','')]:
        assert providers.parse_visual({'events':[dict(event,**{field:value})]},[10,15,19],10,20)==[]
    with pytest.raises(ValueError):
        providers.parse_visual({'wrong':[]},[1,2,3],0,4)


def test_speech_claims_are_uncertain_and_low_quality_is_ignored():
    segment = {'start':2,'end':4,'text':'Matei dois!','avg_logprob':-.2,'no_speech_prob':.01}
    candidates=providers.speech_candidates([segment],8)
    assert candidates[0]['category']=='multi_kill'
    assert candidates[0]['end']==8 and candidates[0]['uncertain']
    assert providers.speech_candidates([dict(segment,no_speech_prob=.95)],8)==[]
    assert providers.speech_candidates([dict(segment,text='Obrigado por assistir')],8)==[]


def test_budgeted_windows_include_uniform_exploration():
    windows=vision_windows([],900,12)
    assert len(windows)==12
    assert all(0<=start<end<=900 for start,end in windows)
    assert windows[-1][1]>850


@pytest.fixture
def analysis_client(tmp_path):
    with TestClient(create_app(tmp_path/'data')) as client:
        yield client


def import_fixture(client,tmp_path):
    video=tmp_path/'source.mp4'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-f','lavfi','-i','color=c=red:s=320x240:r=10:d=3',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True)
    return client.post('/api/jobs',content=video.read_bytes(),headers={'X-Filename':'test.mp4'}).json()


def wait_completed(client,key):
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        result=client.get('/api/analyses/'+key).json()
        if result['status'] not in ('running','queued'):
            return result
        time.sleep(.05)
    pytest.fail('Analysis worker did not finish')


def test_end_to_end_no_models_no_fake_candidates(analysis_client,tmp_path,monkeypatch):
    client=analysis_client
    monkeypatch.setattr(providers,'capabilities',lambda _: {'vision':False,'transcription':False})
    job=import_fixture(client,tmp_path)
    response=client.post(f"/api/jobs/{job['id']}/analyses",json={'vision':True,'transcription':True})
    assert response.status_code==202,response.text
    result=wait_completed(client,response.json()['id'])
    assert result['status']=='completed',result
    assert result['progress']==100 and result['candidates']==[]
    assert any('Gemma' in warning for warning in result['warnings'])
    assert any('faixa de áudio' in warning for warning in result['warnings'])
    assert client.get(f"/api/jobs/{job['id']}/analysis").json()['id']==result['id']
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='stored'


def test_review_range_preview_and_recovery(analysis_client,tmp_path):
    client=analysis_client
    job=import_fixture(client,tmp_path)
    engine=client.app.state.analysis
    key=engine.repo.create(job['id'],{})
    candidate=engine.repo.add(key,{'start':0,'end':2,'category':'audio_peak','reason':'Measured fixture',
                                  'confidence':.25,'uncertain':True,'method':'test-fixture', 'evidence':[]})
    folder=engine.root/key
    folder.mkdir()
    source=client.app.state.store.uploads/client.app.state.store.get(job['id'])['stored_name']
    media.preview(source,0,2,folder/f'{candidate}.mp4',folder,Event())
    engine.repo.preview(candidate,f'{candidate}.mp4')
    response=client.get(f'/api/analyses/{key}/candidates/{candidate}/preview',headers={'Range':'bytes=0-31'})
    assert response.status_code==206 and len(response.content)==32
    for state in ['approved','rejected','pending']:
        assert client.patch(f'/api/analyses/{key}/candidates/{candidate}',json={'state':state}).status_code==200
        assert engine.repo.get(key)['candidates'][0]['review']==state
    assert client.patch(f'/api/analyses/{key}/candidates/{candidate}',json={'state':'invalid'}).status_code==422
    engine.repo.recover()
    assert engine.repo.get(key)['status']=='interrupted'
    assert source.is_file()
    assert client.get('/api/analyses/unknown').status_code==404
    assert client.get(f'/api/analyses/{key}/frames/wrong.jpg').status_code==404


def test_concurrent_analysis_and_cancellation(analysis_client,tmp_path,monkeypatch):
    client=analysis_client
    job=import_fixture(client,tmp_path)
    entered=Event()
    def blocked(source,folder,cancel,duration,progress):
        entered.set()
        assert cancel.wait(5)
        raise media.Cancelled()
    monkeypatch.setattr(media,'sample',blocked)
    response=client.post(f"/api/jobs/{job['id']}/analyses",json={})
    key=response.json()['id']
    assert entered.wait(5)
    assert client.post(f"/api/jobs/{job['id']}/analyses",json={}).status_code==409
    assert client.post(f'/api/analyses/{key}/cancel').status_code==200
    assert wait_completed(client,key)['status']=='cancelled'


def test_invalid_options_and_unknown_job(analysis_client):
    client=analysis_client
    assert client.post('/api/jobs/missing/analyses',json={}).status_code==404
    assert client.post('/api/jobs/missing/analyses',json={'vision_budget':1000}).status_code==422
    assert client.post('/api/jobs/missing/analyses',json={'external_url':'https://example.com'}).status_code==422


def test_whisper_receives_ffmpeg_pcm_without_pyav(tmp_path):
    import wave
    import numpy as np
    from backend.app.analysis.whisper_worker import load_pcm16
    path=tmp_path/'audio.wav'
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,16000,0,'NONE','not compressed'))
        stream.writeframes(np.array([0,16384,-16384],dtype='<i2').tobytes())
    assert load_pcm16(path).tolist()==[0,.5,-.5]
    with wave.open(str(path),'wb') as stream:
        stream.setparams((2,2,16000,0,'NONE','not compressed'))
        stream.writeframes(b'\x00'*8)
    with pytest.raises(ValueError):
        load_pcm16(path)
