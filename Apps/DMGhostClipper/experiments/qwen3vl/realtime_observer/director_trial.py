"""Local Director trial on an already approved, analysed Creator recording."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3

import clip_render as cr
from studio_core import digest, dump
from studio_pipeline import turbo_captions


def cache(path, key, build):
    if path.exists():
        record = json.loads(path.read_text("utf8"))
        if record["key"] != key:
            raise ValueError(f"Ensaio incompatível com {path.name}. Escolhe outra pasta.")
        if record["checksum"] == hashlib.sha256(dump(record["data"]).encode()).hexdigest():
            return record["data"]
        raise ValueError(f"Cache inválida: {path.name}")
    result = build()
    tmp = path.with_suffix(".partial")
    tmp.write_text(dump(dict(key=key, data=result,
                            checksum=hashlib.sha256(dump(result).encode()).hexdigest())), "utf8")
    tmp.replace(path)
    return result


def speech(source, seconds, folder, model, key):
    """Checkpoint in batches. Preserve source time and channel identity."""
    words = []
    for left in range(0, int(seconds)+1, 80):
        if seconds-left < .01:
            break

        def transcribe():
            cuts = [cr.Cut(str(source), min(t+20, seconds), t)
                    for t in range(left, left+80, 20) if seconds-t > .01]
            turbo_captions(cuts, 3, model, True)
            return [[a,b,text,3 if [a,text] in c.upper_words else 2]
                    for c in cuts for a,b,text in c.captions]

        words.extend(cache(folder/f"speech-{left}.json", key, transcribe))
    return sorted(words)

def levels(path, track):
    """Stream 100 ms bins, not the entire decoded recording in memory."""
    import array
    import math
    import subprocess
    result=[]
    with subprocess.Popen(["ffmpeg","-v","error","-nostdin","-i",str(path),
                           "-map",f"0:a:{track-1}","-ar","8000","-ac","1","-f","s16le","-"],
                          stdout=subprocess.PIPE) as process:
        while block:=process.stdout.read(1600):
            samples=array.array("h",block)
            result.append(round(math.sqrt(sum(x*x for x in samples)/len(samples))/32768,6))
        if process.wait():
            raise ValueError("Falha na leitura do áudio")
    return result


def evidence(media, observations, events, live, config, ocr):
    from studio_editorial import native_moments
    from studio_hud import eligible, recorded_cards, recover_gaps
    from observer import WindowsOCR
    signals=eligible(events,observations)
    native=native_moments(media,live,config)
    signals.extend(e for pick in native for e in pick.events if e["source"]=="HUD ordinal")
    if not any(e["source"]=="HUD ordinal" for e in signals):
        signals.extend(recorded_cards(observations))
    if ocr:
        signals.extend(recover_gaps(media,signals,observations,lambda:WindowsOCR(ocr)))
    return signals


def run(home, asset, directory, seconds, plan_only):
    from dataclasses import asdict
    from studio_core import DEFAULTS, atomic
    from studio_editorial import victory_cut
    from studio_pipeline import victory_title, quality, montage_checks
    from studio_director import plan, timeline
    db=(home/"data/library.db").resolve().as_uri()+"?mode=ro"
    with sqlite3.connect(db,uri=True) as conn:
        def read(kind, owner=asset):
            return [json.loads(row[0]) for row in conn.execute(
                "select payload from items where type=? and asset=? order by rowid",(kind,owner))]
        if not conn.execute("select 1 from montages where asset=? and state='ready'",(asset,)).fetchone():
            raise ValueError("Usa uma montagem já aprovada e analisada no Creator")
        media=read("MediaAsset")[0]
        source=Path(media["path"])
        if media["audio"]!=3 or media["width"]*16!=media["height"]*9 or digest(source)!=asset:
            raise ValueError("É necessário o original Aitum 9:16 intacto com três pistas")
        settings={k:dict(v) for k,v in DEFAULTS.items()}
        for name,value in conn.execute("select * from config"):
            settings[name].update(json.loads(value))
        observations=read("Observation")
        events=read("CombatEvent")
        live=read("LiveCandidate","live")
    if not observations:
        raise ValueError("Sem observações da partida")
    directory.mkdir(exist_ok=True,parents=True)
    model=home/"models/faster-whisper-large-v3-turbo"
    cr.PYTHON=Path(settings["IA"]["worker_python"])
    key=asset+digest(cr.WORKER)+digest(model/"model.bin")
    words=speech(source,media["duration"],directory,model,key)
    rms=[cache(directory/f"track-{k}.json",asset,lambda:levels(source,k)) for k in (3,2)]
    config=settings["Configurações"]
    ocr=settings["IA"]["ocr"]
    stamp=source.stat().st_ctime
    live=[e for e in live if stamp-30<=e.get("utc",0)<=stamp+media["duration"]+30]
    proof_key=hashlib.sha256(dump([asset,stamp,observations,events,live,config["duration"],
                                  config.get("event_margins"),config.get("lead_fraction"),ocr,
                                  digest(Path(__file__).with_name("studio_hud.py")),
                                  digest(Path(__file__).with_name("studio_editorial.py"))]).encode()).hexdigest()
    signals=cache(directory/f"evidence-{proof_key[:16]}.json",proof_key,
                  lambda:evidence(media,observations,events,live,config,ocr))
    trusted=[e for e in signals if e.get("source","").startswith(("HUD","OCR"))]
    finale=victory_cut(media,observations,trusted,10)
    decisions=plan(media["duration"],observations,signals,words,*rms,seconds=seconds,finale=finale)
    project=timeline(source,decisions,words)
    victory_title(project,finale)
    project.validate()
    report=dict(render_profile="direct-cuts-unity-v1",asset=asset,seconds=seconds,observations=len(observations),words=len(words),
                decisions=[asdict(c) for c in decisions])
    identity=hashlib.sha256((project.dumps()+dump(report)).encode()).hexdigest()[:16]
    dest=directory/identity
    dest.mkdir(exist_ok=True)
    print(dest,flush=True)
    # Never overwrite an editor's changes during a retry.
    assets={"plan.json":dump(report),"Director.dmgclip":project.dumps()}
    if project.srt():
        assets["Director.srt"]=project.srt()
    for name,payload in assets.items():
        path=dest/name
        if path.exists():
            if path.read_text("utf8")!=payload:
                raise ValueError(f"{name} foi editado. Escolhe outra pasta.")
        else:
            atomic(path,payload)
    if plan_only:
        return
    final=dest/"Director.mp4"
    if not final.exists():
        import tempfile
        with tempfile.TemporaryDirectory(dir=dest) as scratch:
            tmp=Path(scratch)/"output.mp4"
            cr.Job(hard_picture_cuts=True,bypass_unity_tempo=True).render(project,tmp)
            montage_checks(tmp,project)
            qc=quality(tmp,project)
            tmp.rename(final)
    else:
        record=dest/"qc.json"
        if record.exists() and json.loads(record.read_text("utf8"))["sha256"]!=digest(final):
            raise ValueError("O MP4 foi alterado. Escolhe outra pasta.")
        montage_checks(final,project)
        qc=quality(final,project)
    atomic(dest/"qc.json",dump(qc))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("asset",help="SHA-256 do original já aprovado")
    parser.add_argument("directory",type=Path)
    parser.add_argument("--home",type=Path,default=Path(os.environ["LOCALAPPDATA"])/"DMGhostPT/Library")
    parser.add_argument("--seconds",type=int,choices=[0,15,30,60,90],default=0)
    parser.add_argument("--plan-only",action="store_true")
    args=parser.parse_args()
    run(args.home,args.asset,args.directory,args.seconds,args.plan_only)
