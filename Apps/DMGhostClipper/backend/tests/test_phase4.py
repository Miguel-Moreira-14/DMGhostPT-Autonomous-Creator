"""Synthetic unit/integration fixtures. Not real Warzone detections."""
import json
from threading import Event
import pytest
from backend.app.analysis.combat_events import observation, candidate
from backend.app.analysis import detection_v4 as d, vision_v4, evidence_fusion
from backend.app.analysis.multikill_detector import group_kills, clip_events_for_sequences


def observations(items,region='elimination'):
    return [observation({'time':t,'image':f'synthetic-{t}.jpg'}, {'name':region,'text':s},'synthetic-hash') for t,s in items]


def kills(times):
    return d.track_notifications(observations([(t+dt,f'ELIMINATED: Victim{i}') for i,t in enumerate(times) for dt in (0,.5)]),100)[0]


def test_different_victims_close_are_not_suppressed():
    events,_,_=d.track_notifications(observations([(10,'ELIMINATED: Alpha'),(10.5,'ELIMINATED: Alpha'),(12,'ELIMINATED: Bravo'),(12.5,'ELIMINATED: Bravo')]),100)
    assert len(events)==2 and len({e.id for e in events})==2
    assert [e.victim for e in events]==['ALPHA','BRAVO']
    assert all(e.action_time is None for e in events)


def test_persistent_and_disappearing_notifications():
    obs=observations([(t,'ELIMINATED: Alpha') for t in (10,10.5,11,11.5,12,12.5)])
    assert len(d.track_notifications(obs,100)[0])==1
    obs+=observations([(13,''),(14,'ELIMINATED: Alpha'),(14.5,'ELIMINATED: Alpha')])
    assert len(d.track_notifications(obs,100)[0])==2


@pytest.mark.parametrize('text',['ENEMY DOWNED','ASSIST ELIMINATED','KILLCAM ELIMINATED','RESPAWN ELIMINATED','YOU WERE ELIMINATED','+100 XP','SQUAD','ELIMlNATE0'])
def test_context_and_illegibility_do_not_confirm(text):
    assert d.track_notifications(observations([(10,text),(10.5,text)]),100)[0]==[]


def test_single_word_reading_needs_support():
    assert not d.track_notifications(observations([(10,'ELIMINATED')]),100)[0]


def test_one_missing_ocr_sample_does_not_split_supported_notification():
    obs=observations([(10,'ELIMINATED: Alpha'),(10.5,'ELIMINATO'),(11,'ELIMINATED: Alpha')])
    result=d.track_notifications(obs,100)[0]
    assert len(result)==1 and len(result[0].observation_ids)==2


def test_partial_rare_notification_is_a_hint_never_a_detection():
    obs=observations([(10,'ELIMINATED'),(10.5,'ELIMINATED'),(80,'200 SNUAD')],'center')
    assert not any(e.category=='team_wipe' for e in d.track_notifications(obs,100)[0])
    hints=d.observation_hints(obs)
    rare=next(h for h in hints if h['time']==80)
    assert rare['score']>next(h['score'] for h in hints if h['time']==10)


def test_persistent_hint_uses_one_window_and_state_text_is_not_combat():
    obs=observations([(t,'DOUBLE KILL') for t in (10,10.5,11,11.5,12,12.5,13)],'center')
    obs+=observations([(80,'SQUAD WIPED'),(80.5,'SQUAD WIPED')],'center')
    obs+=observations([(2,'DOUBLE XP'),(2.5,'DOUBLE XP')],'state')
    hints=d.observation_hints(obs)
    assert len(hints)==2
    windows,_=d.burst_hints(obs,100,2)
    assert len(windows)==2 and {w['center'] for w in windows}=={10,80}


@pytest.mark.parametrize('text,cat',[('SQUAD WIPED','team_wipe'),('DOUBLE KILL','double_kill'),('TRIPLE KILL','triple_kill'),('INIMIGO ELIMINADO','kill')])
def test_explicit_hud_notifications(text,cat):
    result=d.track_notifications(observations([(10,text),(10.5,text)],'center'),100)[0]
    assert len(result)==1 and result[0].category==cat
    if cat in ('double_kill','triple_kill'): assert not result[0].complete and not result[0].child_ids


def test_double_triple_and_quad_sequences_use_five_second_consecutive_gaps():
    events=kills([313,315,319,324])
    groups=group_kills(events)
    assert len(groups)==1
    assert groups[0].category=='quad_kill'
    assert groups[0].child_ids==[event.id for event in events]
    assert [item['category'] for item in groups[0].lineage]==[
        'double_kill','triple_kill','quad_kill'
    ]
    assert groups[0].notification_time==324
    double=group_kills(events[:2])[0]
    assert double.category=='double_kill' and len(double.child_ids)==2
    triple=group_kills(events[:3])[0]
    assert triple.category=='triple_kill' and len(triple.child_ids)==3
    assert not group_kills(events[:2],boundaries=[(314,314.5)])
    assert not d.detect_squad_wipes(events)


def test_clip_candidates_exclude_child_kills_and_hud_multikill_banners():
    individual=kills([313,315,400])
    groups=group_kills(individual[:2])
    banner=d.track_notifications(observations([(314,'DOUBLE KILL'),(314.5,'DOUBLE KILL')],'center'),500)[0][0]
    clips=clip_events_for_sequences(individual+[banner],groups)
    assert len(clips)==2
    assert clips[0].category=='kill' and clips[0].id==individual[2].id
    assert clips[1].category=='double_kill'
    assert clips[1].child_ids==[individual[0].id,individual[1].id]
    assert banner.id not in {event.id for event in clips}


def test_grouped_kills_remain_in_event_ledger_and_one_sequence_is_one_clip(tmp_path):
    from backend.app.storage import Storage
    from backend.app.analysis.repository import AnalysisRepository

    store=Storage(tmp_path);repo=AnalysisRepository(store);repo.ensure_v4()
    analysis_id=repo.create('job',{'engine_version':4})
    individual=kills([313,315])
    groups=group_kills(individual)
    clips=clip_events_for_sequences(individual,groups)
    assert len(individual)==2 and len(groups)==1 and len(clips)==1

    ledger=individual+groups
    repo.save_combat_events(analysis_id,ledger)
    clip=candidate(clips[0],500)
    candidate_id=repo.add(analysis_id,clip)
    restored=repo.get(analysis_id)
    assert len(restored['events'])==3
    assert sum(event['category']=='kill' for event in restored['events'])==2
    assert len(restored['candidates'])==1
    assert restored['candidates'][0]['combat_event']['category']=='double_kill'
    assert restored['candidates'][0]['combat_event']['child_ids']==[event.id for event in individual]
    with store.connect() as db:
        relations=db.execute(
            "SELECT child_id FROM combat_relations_v4 WHERE analysis_id=? AND parent_id=?",
            (analysis_id,groups[0].id),
        ).fetchall()
        assert {row['child_id'] for row in relations}=={event.id for event in individual}
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_five_second_gap_is_inclusive_and_total_sequence_duration_is_unbounded():
    # 313 -> 318 and 318 -> 323 are both exactly five seconds.
    events=kills([313,318,323,328,333])
    grouped=group_kills(events,max_duration=5)
    assert len(grouped)==1
    assert grouped[0].category=='multi_kill'
    assert len(grouped[0].child_ids)==5
    assert len(grouped[0].lineage)==4

    split=group_kills(kills([313,318.01]))
    assert split==[]


def test_grouping_deduplicates_event_ids_and_does_not_require_activity_or_distinct_victims():
    events=kills([10,12,14])
    grouped=group_kills(events+[events[0]],activity_times=[])
    assert len(grouped)==1 and len(grouped[0].child_ids)==3


def test_sequence_clip_bounds_cover_first_and_last_eliminations():
    from backend.app.analysis.combat_events import candidate
    events=kills([313,315,320])
    grouped=group_kills(events)[0]
    clip=candidate(grouped,1000)
    assert clip['start']==events[0].uncertainty_interval[0]-4
    assert clip['end']==events[-1].uncertainty_interval[1]+6


@pytest.mark.parametrize('budget',[1,2,3,16])
def test_strata_and_budget(budget):
    hints=[dict(time=t,score=3) for t in range(10,900,10)]
    windows,report=d.select_windows(hints,900,budget)
    assert len(windows)+report['reserved']<=budget
    if budget==16:
        assert len(windows)==14
        assert all(x['windows']>=2 for x in report['strata'])
        assert report['excluded']


def test_strict_gemma_schema_and_conflicts():
    proposal={'category':'kill','frame_indices':[0,1],'literal_text':'ELIMINATED','legible':True,'attributed_to_player':True,'contradiction':'','explanation':'Texto visível nas imagens.'}
    payload={'perspective':'own_gameplay','findings':[proposal],'uncertainty':'Por verificar.'}
    images=[dict(file='synthetic.jpg',sha256='synthetic')]*3
    found,decisions=vision_v4.parse(payload,[10,10.5,11],images)
    assert len(found)==1
    with pytest.raises(ValueError):vision_v4.parse(dict(payload, invented_timestamp=123),[10,11,12],images)
    for index in (-1,4,999):
        bad=dict(proposal,frame_indices=[index])
        with pytest.raises(ValueError):
            vision_v4.parse(dict(payload,findings=[bad]),[10,11,12],images)
    bounds=vision_v4.Finding.model_json_schema()['properties']['frame_indices']['items']
    assert bounds['minimum']==0 and bounds['maximum']==3
    crop=dict(proposal,frame_indices=[3])
    assert vision_v4.parse(dict(payload,findings=[crop]),[10,10.5,11,10.5],images+[images[0]])[0][0]['time']==10.5
    found[0]['perspective']='killcam'
    result,_=evidence_fusion.fuse(kills([10]),found)
    assert result[0].confidence.level=='weak' and result[0].conflicts


def test_gemma_unattributed_event_is_not_visual_agreement():
    proposal=dict(category='kill',frame_indices=[0],literal_text='ELIMINATED',legible=True,
                  attributed_to_player=False,contradiction='',explanation='Atribuição não sustentada.')
    findings,decisions=vision_v4.parse(dict(perspective='own_gameplay',findings=[proposal],uncertainty=''),
                                     [10],[dict(file='synthetic.jpg',sha256='synthetic')])
    assert decisions[0]['rejection']=='not_attributed_to_player'
    assert findings[0]['attributed_to_player'] is False
    result,_=evidence_fusion.fuse(kills([10]),findings)
    assert result[0].confidence.level=='weak'
    assert result[0].confidence.components['attribution_conflict']
    assert not result[0].confidence.components['visual_agreement']


def test_migration_roundtrip_preserves_history(tmp_path):
    from backend.app.storage import Storage
    from backend.app.analysis.repository import AnalysisRepository
    store=Storage(tmp_path);repo=AnalysisRepository(store);old=repo.create('job',{'engine_version':3})
    before=repo.get(old)
    repo.ensure_v4();repo.ensure_v4();assert repo.get(old)==before
    key=repo.create('job',{'engine_version':4});obs=observations([(10,'ELIMINATED: Alpha'),(10.5,'ELIMINATED: Alpha')])
    repo.save_observations(key,obs)
    event=d.track_notifications(obs,100)[0][0];cid=repo.add(key,candidate(event,100))
    restored=repo.get(key)['candidates'][0]
    assert restored['combat_event']['id']==event.id
    assert repo.review(key,cid,'rejected') and repo.get(key)['candidates'][0]['review']=='rejected'
    assert repo.get(key)['candidates'][0]['combat_event']['review']=='rejected'
    with store.connect() as db:assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_ocr_language_arguments_and_unavailable(monkeypatch):
    from backend.app.analysis import ocr
    captured=[]
    def fail(command,**kwargs): captured.append(command);raise OSError('synthetic unavailable')
    monkeypatch.setattr(ocr.subprocess,'Popen',fail)
    for language in ('en-US','pt-PT',None):
        with pytest.raises(OSError):ocr.WindowsOCR(language)
        assert ('-LanguageTag' in captured[-1])==(language is not None)


def test_pipeline_cancelled_preserves_partial_run(tmp_path,monkeypatch):
    from backend.app.storage import Storage
    from backend.app.analysis.engine import AnalysisEngine
    from backend.app.analysis import pipeline_v4,media
    store=Storage(tmp_path);engine=AnalysisEngine(store);engine.repo.ensure_v4()
    source=store.uploads/'synthetic.bin';source.write_bytes(b'not a real video')
    key=engine.repo.create('synthetic',{'engine_version':4})
    cancel=Event();cancel.set()
    monkeypatch.setattr(pipeline_v4.ResourceMonitor,'start',lambda self:None)
    monkeypatch.setattr(pipeline_v4.ResourceMonitor,'finish',lambda self:{'synthetic':True})
    pipeline_v4.run(engine,key,dict(stored_name=source.name,duration=10),{'engine_version':4},cancel)
    assert engine.repo.get(key)['status']=='cancelled'
    assert source.read_bytes()==b'not a real video'


def test_v4_end_to_end_and_historical_api(tmp_path,monkeypatch):
    import subprocess,time,imageio_ffmpeg
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    from backend.app.analysis import providers,pipeline_v4
    monkeypatch.setattr(pipeline_v4.ResourceMonitor,'start',lambda self:None)
    monkeypatch.setattr(pipeline_v4.ResourceMonitor,'finish',lambda self:{'synthetic':True})
    monkeypatch.setattr(providers,'capabilities',lambda _: {'vision':False,'transcription':False})
    source=tmp_path/'synthetic.mp4'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-f','lavfi','-i','color=c=black:s=320x240:r=10:d=2','-c:v','libx264',str(source)],check=True)
    with TestClient(create_app(tmp_path/'data')) as client:
        job=client.post('/api/jobs',content=source.read_bytes(),headers={'X-Filename':source.name}).json()
        old=client.app.state.analysis.repo.create(job['id'],{'engine_version':3})
        before=client.get('/api/analyses/'+old).json()
        response=client.post(f'/api/jobs/{job["id"]}/analyses',json={'engine_version':4,'ocr':False,'vision':False,'transcription':False})
        assert response.status_code==202,response.text
        key=response.json()['id'];deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            run=client.get('/api/analyses/'+key).json()
            if run['status'] not in ('running','queued'):break
            time.sleep(.1)
        assert run['status']=='completed',run
        assert run['candidates']==[]
        assert client.get('/api/analyses/'+old).json()==before
        assert client.get(f'/api/analyses/{key}/diagnostics/combat-events.json').status_code==200
        assert client.get(f'/api/analyses/{key}/validation').status_code==422


def test_migration_rolls_back_on_ddl_failure(tmp_path,monkeypatch):
    import sqlite3
    from contextlib import contextmanager
    from backend.app.storage import Storage
    from backend.app.analysis.repository import AnalysisRepository
    store=Storage(tmp_path);repo=AnalysisRepository(store);original=store.connect
    @contextmanager
    def failing():
        with original() as db:
            db.set_authorizer(lambda op,name,*rest: sqlite3.SQLITE_DENY if op==sqlite3.SQLITE_CREATE_TABLE and name=='combat_events_v4' else sqlite3.SQLITE_OK)
            yield db
    monkeypatch.setattr(store,'connect',failing)
    with pytest.raises(sqlite3.DatabaseError):repo.ensure_v4()
    with original() as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='observations_v4'").fetchone()


def test_gemma_failure_keeps_raw_response(tmp_path,monkeypatch):
    class Reply:
        text='{"message":{"content":"bad-json"}}'
        def json(self):return json.loads(self.text)
        def raise_for_status(self):pass
    class Client:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,*args,**kwargs):return Reply()
    monkeypatch.setattr(vision_v4.httpx,'Client',Client)
    path=tmp_path/'synthetic.jpg';path.write_bytes(b'synthetic')
    trace=tmp_path/'trace.json'
    with pytest.raises(ValueError):vision_v4.analyse([path]*4,[1,2,3,2],{},True,Event(),trace)
    saved=json.loads(trace.read_text())
    assert saved['raw_response']['message']['content']=='bad-json' and saved['errors']


def test_v4_group_and_child_cannot_both_count_in_validation(tmp_path,monkeypatch):
    import hashlib
    from types import SimpleNamespace
    from backend.app.analysis import validation
    source=tmp_path/'synthetic.bin';source.write_bytes(b'synthetic validation only')
    reference={'version':2,'video':{'sha256':hashlib.sha256(source.read_bytes()).hexdigest()},'events':[
        {'id':'R1','time_seconds':12,'category':'multi_kill','subtype':'double_kill','individual_eliminations':2},
        {'id':'R2','time_seconds':10,'category':'kill','individual_eliminations':1}]}
    ref=tmp_path/'reference.json';ref.write_text(json.dumps(reference));monkeypatch.setattr(validation,'REFERENCE',ref)
    events=kills([10,12]);group=group_kills(events,activity_times=[11])[0]
    candidates=[dict(candidate(group,100),id='G'),dict(candidate(events[0],100),id='C')]
    analysis={'id':'A','job_id':'J','summary':{},'candidates':candidates}
    engine=SimpleNamespace(store=SimpleNamespace(root=tmp_path,uploads=tmp_path,get=lambda _: {'stored_name':source.name}))
    reviews=[dict(candidate_id='G',reference_id='R1',verdict='confirmed',reviewer='synthetic',evidence_note='Synthetic fixture'),
             dict(candidate_id='C',reference_id='R2',verdict='confirmed',reviewer='synthetic',evidence_note='Synthetic fixture')]
    report=validation.evaluate_analysis(engine,analysis,reviews=reviews)
    assert report['confirmed_true_positives']==1 and report['individual_eliminations_confirmed']==2


def test_decoder_probe_cpu_fallback(tmp_path,monkeypatch):
    from backend.app.analysis import pipeline_v4,media
    assert pipeline_v4.select_decoder(tmp_path/'absent','cpu',tmp_path,Event())[0] is None
    import av
    class Stream:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        streams=type('Streams',(),{'video':[type('Video',(),{'codec_context':type('Context',(),{'codec':type('Codec',(),{'id':av.codec.Codec('av1','r').id})()})()})()]})()
    monkeypatch.setattr(av,'open',lambda _:Stream())
    monkeypatch.setattr(media,'run_ffmpeg',lambda *args,**kwargs: (_ for _ in ()).throw(media.MediaError('synthetic unavailable GPU')))
    decoder,details=pipeline_v4.select_decoder(tmp_path/'synthetic','auto',tmp_path,Event())
    assert decoder is None and 'fallback_reason' in details
