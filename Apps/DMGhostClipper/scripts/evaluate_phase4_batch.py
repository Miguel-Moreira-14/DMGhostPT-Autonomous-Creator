"""Run already imported evaluation clips sequentially through the localhost API.

No reference timestamps are loaded. The engine is frozen before this evaluation.
Only new runs and the separate batch report are written.
"""
import json
import time
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]
PORTRAIT_REGIONS=[
    dict(name='notification',x=.6,y=.25,w=.4,h=.45),
    dict(name='center',x=.35,y=.4,w=.65,h=.3),
    dict(name='elimination',x=0,y=.72,w=1,h=.28),
    dict(name='state',x=.05,y=.25,w=.9,h=.15),
]


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wait-for',required=True)
    args=parser.parse_args()
    manifest=ROOT/'data/evaluation_phase4_clips.json'
    output=ROOT/'data/evaluation_phase4_batch.json'
    with httpx.Client(base_url='http://127.0.0.1:8765',timeout=30,trust_env=False) as client:
        while client.get('/api/analyses/'+args.wait_for).json()['status'] in ('queued','running'):
            time.sleep(5)
        entries=json.loads(manifest.read_text(encoding='utf-8'))
        if len(entries)!=6:raise RuntimeError('A importação dos seis clips ainda não terminou.')
        results=[]
        for entry in entries:
            job=entry['job'];portrait=job['width']<job['height']
            config=dict(engine_version=4,vision=True,vision_cpu=False,vision_budget=4,
                        second_pass_budget=1,burst_budget=6,transcription=False,ocr_language='en-US',video_decoder='auto')
            if portrait:config.update(hud_regions=PORTRAIT_REGIONS,overlay_masks=[[0,0,1,.25]])
            response=client.post(f'/api/jobs/{job["id"]}/analyses',json=config);response.raise_for_status()
            analysis=response.json();key=analysis['id']
            print(json.dumps({'started':job['filename'],'analysis_id':key}),flush=True)
            while analysis['status'] in ('running','queued'):
                time.sleep(5);response=client.get('/api/analyses/'+key);response.raise_for_status();analysis=response.json()
            results.append(dict(filename=job['filename'],source_sha256=entry['sha256'],analysis=analysis,
                annotation_status=entry['annotation_status'],layout_profile='portrait_stream' if portrait else 'default'))
            output.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'finished':job['filename'],'status':analysis['status'],'candidates':len(analysis['candidates'])}),flush=True)


if __name__=='__main__':main()
