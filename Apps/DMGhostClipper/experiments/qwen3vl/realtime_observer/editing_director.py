"""Opt-in local DMGhostPT edit pass for the verified 1080x1920 Aitum split."""
import argparse
import json
from pathlib import Path
import subprocess
import numpy as np
import clip_render as cr
from clip_effects import starts

STRENGTH = {"leve": .55, "normal": 1., "forte": 1.4}


def motion(c):
    raw = subprocess.check_output(["ffmpeg","-v","error","-ss",str(c.start),
        "-t",str(c.duration),"-i",c.path,"-an","-vf","fps=5,scale=90:160",
        "-pix_fmt","gray","-f","rawvideo","-"])
    frames = np.frombuffer(raw,np.uint8).reshape(-1,160,90).astype(float)
    delta = abs(np.diff(frames,axis=0))
    return (delta[:,5:48,26:78].mean((1,2)), delta[:,65:134,10:80].mean((1,2)))


def voices(c):
    return [(a-c.start,b-c.start) for a,b,w in c.captions if [a,w] not in c.upper_words]


def duck_filter(windows):
    # Only recognised mic words, with attack and release. Never key off the mix.
    ramps = [f"clip(min((t-({float(a):.4f})+0.10)/0.10,({float(b):.4f}+0.35-t)/0.35),0,1)"
             for a,b in windows]
    return "volume='1-0.72*min(1,"+("+".join(ramps) or "0")+")':eval=frame"


def decide(c, event, cam, game, strength, victory=False):
    ctx = event["context"]
    words = voices(c)
    peak = float(np.percentile(game,85))
    count = max([len(ctx.get("ordinals",[]))]+[
        {"double_kill":2,"triple_kill":3,"quad_kill":4}.get(e["kind"],0)
        for e in event["evidence"]])
    at = ctx.get("first",event["end"]-2)-c.start
    at = min(c.duration-.6,max(.6,at))
    candidates = [i for i in range(len(cam)) if any(a-.25<=i/5<=b+.55 for a,b in words)]
    best = max(candidates,key=lambda i:cam[i],default=None)
    reaction = best is not None and cam[best]>max(3,np.median(cam)*1.3)
    tag = ""
    if victory:
        style = "final"
    elif count >= 2:
        style = "serie"
        tag = {2:"DOUBLE KILL",3:"TRIPLE KILL"}.get(count,"QUAD KILL")
        at = max([at]+[e["at"]-c.start for e in event["evidence"] if e["kind"].endswith("_kill")])
    elif event["kind"]=="squad_wipe":
        style,tag = "equipa","SQUAD WIPE"
    elif reaction:
        style = "reacao"
    elif c.duration<6 or peak>36:
        style = "direto"
    elif c.duration>9 or event["score"]>=65 or peak>18:
        style = "jogo"
    else:
        style = "direto"
    focus = "camera" if style=="reacao" else "jogo" if style in ("serie","equipa","jogo") else "natural"
    if focus=="camera":
        at = best/5
    left = max(.08,at-(1.4 if style=="jogo" else .62))
    right = min(c.duration-.06,at+1.15)
    return dict(source=[c.start,c.end],style=style,focus=focus,tag=tag,
                score=event["score"],action=round(peak,2),camera_motion=round(float(max(cam)),2),
                voice=words,reaction=bool(reaction),start=round(left,3),end=round(right,3),
                amount=STRENGTH[strength],transition="cut",speed=1,audio="original")


class Editing:
    def __init__(self, rows):
        self.rows=rows

    def segment(self, graph, i, src, vf, w,h,fps,c):
        row=self.rows[i]
        if (w,h,fps)!=(1080,1920,60) or c.speed!=1 or row["source"]!=[c.start,c.end]:
            raise ValueError("Plano incompatível com o corte ou formato.")
        a,b=float(row["start"]),float(row["end"])
        gain=float(row["amount"])
        if not (0<=a<b<=c.duration and 0<=gain<=1.5):
            raise ValueError("Intervalo ou força inválida.")
        env=f"sin(PI/2*clip(min((t-{a})/0.43,({b}-t)/0.48),0,1))^2"
        label=f"edit{i}"
        graph.append(src+",".join(vf+["setpts=PTS-STARTPTS"])+f"[{label}]")
        if row["focus"]!="natural":
            graph.append(f"[{label}]split[cam{i}][play{i}]")
            graph.append(f"[play{i}]crop=1080:1312:0:608[game{i}]")
            filters=["crop=1080:608:0:0"]
            if row["focus"]=="camera":
                filters += [f"scale=w='2*round(540*(1+{.16*gain}*{env}))':h='2*round(304*(1+{.16*gain}*{env}))':eval=frame",
                            "crop=1080:608:2*round((iw-1080)*0.40):2*round((ih-608)*0.32)","setsar=1"]
            else:
                filters += [f"eq=contrast='1-{.23*gain}*{env}':brightness='-{.115*gain}*{env}':eval=frame"]
            graph.append(f"[cam{i}]"+",".join(filters)+f"[top{i}]")
            graph.append(f"[top{i}][game{i}]vstack=2[stack{i}]")
            label=f"stack{i}"
        tag=row["tag"]
        if tag:
            if tag not in ("DOUBLE KILL","TRIPLE KILL","QUAD KILL","SQUAD WIPE"):
                raise ValueError("Grafismo inválido.")
            graph.append(f"[{label}]drawtext=fontfile='C\\:/Windows/Fonts/segoeuib.ttf':text='{tag}':fontsize=40:"
                         f"fontcolor=0x44E4FF:box=1:boxborderw=15:boxcolor=0x081220@0.84:"
                         f"x='48-18*(1-{env})':y=485:alpha='{env}'[tag{i}]")
            label=f"tag{i}"
        return f"[{label}]"


def run(folder, dest, strength="normal", music=None, effect=None, reuse=None):
    from studio_pipeline import quality, montage_checks
    project=cr.Project.load(folder/"Director.dmgclip")
    selected=[d for d in json.loads((folder/"plan.json").read_text("utf8"))["decisions"] if d["selected"]]
    if len(selected)!=len(project.cuts):
        raise ValueError("Plano incompleto")
    dest.mkdir(parents=True,exist_ok=False)
    rows=[]
    saved=json.loads(reuse.read_text("utf8")) if reuse else None
    project.voice_envelope=[]
    for i,(off,c,d) in enumerate(zip(starts(project.cuts),project.cuts,selected)):
        if abs(d["start"]-c.start)>.05 or abs(d["end"]-c.end)>.05 or cr.probe(c.path)[:2] not in ((1080,1920),[1080,1920]):
            raise ValueError(f"Confirmar corte {i+1}")
        win=any(l.text=="VITÓRIA" and off<=l.start<off+c.duration for l in project.layers)
        row=saved[i] if saved else decide(c,d,*motion(c),strength,win)
        rows.append(row)
        project.voice_envelope.extend((off+a,off+b) for a,b in voices(c))
        if effect and (row["tag"] or win):
            project.layers.append(cr.layers.Layer("Áudio",off+row["start"],min(.6,c.duration-row["start"]),
                                                 path=str(effect.resolve()),volume=12,fade=.05))
        print(i+1,row["style"],flush=True)
    if music:
        project.music=str(music.resolve())
        project.mix=9
        project.duck=True
    (dest/"editing.json").write_text(json.dumps(rows,indent=2),"utf8")
    (dest/"Visual.dmgclip").write_text(project.dumps(),"utf8")
    (dest/"Visual.srt").write_text(project.srt(),"utf8")
    job=cr.Job(hard_picture_cuts=True,bypass_unity_tempo=True)
    job.editing=Editing(rows)
    target=dest/"Visual.mp4"
    job.render(project,target)
    montage_checks(target,project)
    (dest/"qc.json").write_text(json.dumps(quality(target,project)),"utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("dest",type=Path)
    parser.add_argument("--strength",choices=STRENGTH,default="normal")
    for option in ("music","effect","reuse"):
        parser.add_argument("--"+option,type=Path)
    run(**vars(parser.parse_args()))
