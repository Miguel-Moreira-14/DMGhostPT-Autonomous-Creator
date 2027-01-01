"""Non-destructive timeline. Source times in seconds, captions relative to source."""
from functools import lru_cache
from dataclasses import dataclass, field, asdict, replace
import json
import math
import re
import clip_effects as fx
import clip_layers as layers
import portrait_mask as ai
import os
from pathlib import Path
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[3]
import sys
SPEECH = Path(os.getenv("DMG_HOME",ROOT))
PYTHON=Path(sys.executable).with_name("python.exe")
SPEECH_MODEL=SPEECH/"models/faster-whisper-base"
WORKER = ROOT / "backend/app/analysis/whisper_worker.py"
FORMATS = {"Original": None, "9:16": (1080,1920), "16:9": (1920,1080), "1:1": (1080,1080), "4:5": (1080,1350)}
LOOKS = {"Natural":"null", "Cinema":"eq=contrast=1.12:saturation=0.82",
         "Vivo":"eq=contrast=1.08:saturation=1.35", "Preto e branco":"hue=s=0"}
COLORS = {"Branco":"&H00FFFFFF", "Amarelo":"&H0000FFFF", "Ciano":"&H00FFFF00"}
VIDEO = ".mp4 .mov .mkv .webm .avi .m4v .ts".split()
AUDIO = ".wav .mp3 .m4a .flac .ogg .aac".split()
FLAGS = getattr(subprocess,"CREATE_NO_WINDOW",0)


def media(path, extensions):
    p=Path(path)
    if not p.is_absolute() or p.drive.startswith("\\\\") or p.suffix.lower() not in extensions or not p.is_file():
        raise ValueError(f"Ficheiro local inválido ou em falta — {p.name}")
    return str(p)


def probe(path):
    meta=Path(path).stat()
    return _probe(str(path),meta.st_mtime_ns,meta.st_size)


@lru_cache(maxsize=256)
def _probe(path,modified,size):
    p=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-show_streams",
                      "-show_format","-of","json",str(path)],capture_output=True,timeout=20,creationflags=FLAGS)
    if p.returncode:
        raise ValueError("Não foi possível ler o vídeo.")
    data=json.loads(p.stdout)
    v=next((x for x in data["streams"] if x["codec_type"]=="video" and not x["disposition"]["attached_pic"]),None)
    if not v:
        raise ValueError("Sem imagem de vídeo.")
    w,h=v["width"],v["height"]
    if any(int(r.get("rotation",0))%180 for r in v.get("side_data_list",[])):
        w,h=h,w
    return w,h,float(v.get("duration") or data["format"]["duration"]),sum(x["codec_type"]=="audio" for x in data["streams"])


def check(n,low,high):
    if type(n) not in (int,float) or not math.isfinite(n) or not low<=n<=high:
        raise ValueError(f"Valor fora do intervalo {low} – {high}.")
    return n


@dataclass
class Cut:
    path: str
    end: float
    start: float=0
    speed: float=1
    volume: float=100
    track: int=1
    zoom: float=1
    brightness: float=0
    contrast: float=1
    saturation: float=1
    rotation: int=0
    denoise: bool=False
    interpolate: bool=False
    stabilize: bool=False
    look: str="Natural"
    fill: bool=False
    mirror: bool=False
    fade: float=0
    captions: list=field(default_factory=list)
    style: str="Estática"
    transition: str="Corte"
    seconds: float=.4
    keys: list=field(default_factory=list)
    cx: float=50
    cy: float=50
    mask: str="Sem máscara"
    mw: float=35
    mh: float=35
    feather: float=4
    key: str="Desligado"
    keycolor: str="00ff00"
    tolerance: float=.2
    back: str="Preto"
    backdrop: str=""
    ai_start: float=0
    ai_end: float=0
    effect: str="Nenhum"
    animation: str="Nenhuma"
    strength: float=50
    easing: str="Linear"
    upper_words: list=field(default_factory=list)
    game_view: bool=False  # Legacy projects only. Never duplicate the picture.

    @property
    def duration(self):
        return (self.end-self.start)/self.speed

    def split(self,t):
        at=round(self.start+t*self.speed,4)
        if min(self.end-at,at-self.start)<.1:
            raise ValueError("Divide no interior do segmento.")
        return replace(self,end=at,transition="Corte"),replace(self,start=at)

    def validate(self,length):
        check(self.start,0,length)
        check(self.end,self.start+.099,length+.01)
        check(self.speed,.5,2)
        check(self.volume,0,300)
        check(self.zoom,1,3)
        check(self.brightness,-.5,.5)
        check(self.contrast,.1,3)
        check(self.saturation,0,3)
        if self.rotation not in (0,90,180,270):
            raise ValueError("Rotação inválida.")
        check(self.fade,0,5)
        check(self.ai_start,0,86400)
        check(self.ai_end,0,172800)
        check(self.strength,0,100)
        if self.effect not in fx.EFFECTS or self.animation not in fx.MOVES or self.easing not in fx.EASING:
            raise ValueError("Animação ou efeito inválido.")
        if self.backdrop:
            media(self.backdrop,[".png",".jpg",".jpeg",".webp"])
        check(self.seconds,.1,3)
        check(self.cx,0,100)
        check(self.cy,0,100)
        check(self.mw,1,100)
        check(self.mh,1,100)
        check(self.feather,0,20)
        check(self.tolerance,.01,1)
        if (self.transition not in fx.TRANSITIONS or self.style not in fx.STYLES or self.key not in fx.KEYS
                or self.mask not in fx.MASKS or self.back not in fx.BACKS or not re.fullmatch("[a-fA-F0-9]{6}",self.keycolor)):
            raise ValueError("Efeito ou cor inválidos.")
        last=-1
        for t,x,y,z in self.keys:
            check(t,0,length+.001)
            check(x,0,100)
            check(y,0,100)
            check(z,1,3)
            if t-last<.00001:
                raise ValueError("Keyframes fora de ordem ou repetidos.")
            last=t
        if self.look not in LOOKS:
            raise ValueError("Filtro desconhecido.")
        for a,b,text in self.captions:
            check(a,0,length)
            check(b,a+.001,length+.1)
            if not isinstance(text,str):
                raise ValueError("Legenda inválida.")


@dataclass
class Project:
    cuts: list=field(default_factory=list)
    format: str="Original"
    fps: int=30
    color: str="Branco"
    size: int=17
    music: str=""
    mix: float=20
    layers: list=field(default_factory=list)
    resolution: str="Projeto"
    quality: str="Alta"
    duck: bool=False
    highlights: dict=field(default_factory=dict)
    subtitle_font: str="Arial"
    subtitle_outline: float=2.5
    subtitle_position: str="Automática"

    def validate(self):
        if self.subtitle_font not in ("Arial","Segoe UI","Impact","Verdana") or self.subtitle_position not in ("Automática","Alta","Média","Baixa"):
            raise ValueError("Estilo de legendas inválido")
        check(self.subtitle_outline,0,8)
        if not self.cuts:
            raise ValueError("Adiciona pelo menos um vídeo.")
        if self.format not in FORMATS or self.color not in COLORS or self.fps not in (24,30,60):
            raise ValueError("Formato, cor ou FPS inválidos.")
        if self.resolution not in layers.SIZES or self.quality not in layers.QUALITY:
            raise ValueError("Resolução ou qualidade desconhecida.")
        for layer in self.layers:
            layer.validate()
        check(self.size,10,32)
        check(self.mix,0,100)
        if self.music:
            media(self.music,AUDIO)
        info={}
        for c in self.cuts:
            if c.path not in info:
                info[c.path]=probe(media(c.path,VIDEO))
            c.validate(info[c.path][2])
            if type(c.track) is not int or not 1<=c.track<=max(1,info[c.path][3]):
                raise ValueError("Pista de áudio inválida.")
        return info

    def dumps(self):
        return json.dumps(asdict(self),ensure_ascii=False,indent=2,allow_nan=False)

    @classmethod
    def load(cls,path):
        data=json.loads(Path(path).read_text("utf8"))
        cuts=[Cut(**row) for row in data.pop("cuts")]
        data["layers"]=[layers.Layer(**row) for row in data.get("layers",[])]
        obj=cls(cuts,**data)
        obj.validate()
        return obj

    def lines(self):
        for offset,c in zip(fx.starts(self.cuts),self.cuts):
            for a,b,text in sorted(c.captions):
                if a<c.end and b>c.start and text.strip():
                    yield offset+(max(a,c.start)-c.start)/c.speed,offset+(min(b,c.end)-c.start)/c.speed,text


    def srt(self):
        def stamp(t):
            m,ms=divmod(round(t*1000),1000)
            return f"{m//3600:02}:{m//60%60:02}:{m%60:02},{ms:03}"
        return "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n"
                       for i,(a,b,text) in enumerate(self.lines(),1))


def separate_audio(cuts, info):
    # Explicit solo exports must never carry a muted microphone on another track.
    return any(info[c.path][3] == 3 for c in cuts) and all(c.track == 1 for c in cuts)


def join_stems(graph, cuts):
    """Match the video cut boundaries including speed changes and crossfades."""
    for track in (2, 3):
        current = f"stem{track}_0"
        for i in range(1, len(cuts)):
            out = f"joined{track}_{i}"
            overlap = fx.overlap(cuts, i-1)
            effect = f"acrossfade=d={overlap}" if overlap else "concat=n=2:v=0:a=1"
            graph.append(f"[{current}][stem{track}_{i}]{effect}[{out}]")
            current = out
        graph.append(f"[{current}]anull[isolated{track}]")


def caption_words(rows,allow_draft=False):
    words=[]
    review=False
    for row in rows:
        prob=row.get("no_speech_prob",0)
        score=row.get("avg_logprob",0)
        part=row.get("words",[])
        if prob>=.5 or not part:
            continue
        if score<=-1:
            if not allow_draft or score<=-1.35 or prob>=.45:
                continue
            review=True
        if len(part)>=8 and len({w["text"].casefold() for w in part})<len(part)*.35:
            continue
        if len(part)>max(6,7*(row["end"]-row["start"])):
            continue
        words.extend(part)
    return words,review


class Job:
    def __init__(self, *, hard_picture_cuts=False, bypass_unity_tempo=False):
        self.bypass_unity_tempo=bypass_unity_tempo
        self.hard_picture_cuts=hard_picture_cuts
        self.cancelled=threading.Event()
        self.process=None
        self.progress=None

    def fraction(self):
        if not self.progress:
            return None
        path,seconds=self.progress
        try:
            content=path.read_text("utf8")
            if seconds:
                n=[float(x.split("=")[1]) for x in content.splitlines() if x.startswith("out_time_us=")]
                return min(.99,n[-1]/1e6/seconds)
            return min(.99,float(content))
        except (ValueError,OSError,IndexError):
            return None

    def cancel(self):
        self.cancelled.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()

    def run(self,args,folder):
        if self.cancelled.is_set():
            raise InterruptedError("Cancelado.")
        with subprocess.Popen(args,cwd=folder,creationflags=FLAGS,stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE,env=dict(os.environ,HF_HUB_OFFLINE="1",
                              HF_HUB_DISABLE_TELEMETRY="1")) as p:
            self.process=p
            if self.cancelled.is_set():
                self.cancel()
            err=p.communicate()[1]
            self.process=None
            if self.cancelled.is_set():
                raise InterruptedError("Cancelado.")
            if p.returncode:
                raise RuntimeError(err.decode("utf8","replace")[:750] or "Falha no processamento.")

    def transcribe(self,c,words=False,portuguese=False):
        self.review_speech=False
        if not probe(media(c.path,VIDEO))[3]:
            raise ValueError("Este vídeo não tem faixa de áudio.")
        python=PYTHON
        model=SPEECH_MODEL
        if not python.is_file() or not (model/"model.bin").is_file():
            raise ValueError("Faster-Whisper Base local indisponível.")
        with tempfile.TemporaryDirectory() as tmp:
            self.run(["ffmpeg","-v","error","-nostdin","-ss",str(c.start),"-protocol_whitelist","file,pipe",
                      "-i",c.path,"-t",str(c.end-c.start),"-map",f"0:a:{c.track-1}","-vn","-ac","1","-ar","16000",
                      *(["-af","aresample=16000,aformat=sample_fmts=s16:channel_layouts=mono,highpass=f=90,volume=12dB"] if portuguese else []),
                      "-c:a","pcm_s16le","voice.wav"],tmp)
            self.progress=(Path(tmp)/"speech.progress",None)
            self.run([str(python),"-B",str(WORKER),str(model),"voice.wav","speech.json"]+(["--words"] if words else [])+(["--pt"] if portuguese else []),tmp)
            rows=json.loads((Path(tmp)/"speech.json").read_text("utf8"))["segments"]
            if words:
                # Keep only time ranges for locally retrying VAD speech rejected
                # by the confidence of a longer, silence-heavy context.
                self.speech_windows=[(w["start"]+c.start,w["end"]+c.start)
                    for row in rows for w in row.get("words",[])
                    if .01<w["end"]-w["start"]<2.5]
                rows,self.review_speech=caption_words(rows,portuguese)
            return [[round(c.start+r["start"],3),min(c.end,round(c.start+r["end"],3)),r["text"]]
                    for r in rows if r["text"] and r["start"]<min(c.end-c.start,r["end"])-.01]

    def still(self,project,position,folder):
        """Render a short window around the playhead with the same composition graph."""
        starts=list(fx.starts(project.cuts))
        active=[i for i,(start,c) in enumerate(zip(starts,project.cuts)) if start<=position<start+c.duration]
        if not active:
            active=[len(starts)-1]
        source=project.cuts[0]
        if project.format=="Original":
            dimensions=probe(source.path)[:2]
            if source.rotation in (90,270):
                dimensions=dimensions[::-1]
        else:
            dimensions=FORMATS[project.format]
        src=project.cuts[active[0]]
        last=project.cuts[active[-1]]
        left=max(starts[active[0]],position-.12)
        right=min(starts[active[-1]]+last.duration,position+.28)
        if len(active)>1:
            # Keep enough media either side to preserve transition overlap limits.
            duration=fx.overlap(project.cuts,active[0])
            left=max(starts[active[0]],starts[active[1]]+duration-duration/.45-.02)
            right=min(starts[active[1]]+last.duration,starts[active[1]]+duration/.45+.02)
        else:
            if src.fade and left-starts[active[0]]<src.fade:
                left=starts[active[0]]
            left=max(starts[active[0]],min(left,right-.24))
        cuts=[]
        for i in active:
            c=project.cuts[i]
            a=max(0,left-starts[i])
            b=min(c.duration,right-starts[i])
            cuts.append(replace(c,start=c.start+a*c.speed,end=c.start+b*c.speed,volume=0,
                                fade=c.fade if c.fade and (a<c.fade or c.duration-b<c.fade) else 0))
        visible=[]
        for layer in project.layers:
            if layer.kind=="Áudio" or not layer.enabled or layer.start>=right or layer.start+layer.duration<=left:
                continue
            consumed=max(0,left-layer.start)
            visible.append(replace(layer,start=max(0,layer.start-left),duration=max(.05,layer.duration-consumed),
                                   volume=0,offset=layer.offset+consumed,
                                   fade=layer.fade if consumed<layer.fade else 0))
            visible[-1].elapsed=consumed
        for item,i in zip(cuts,active):
            item.elapsed=(item.start-project.cuts[i].start)/item.speed
            item.full_duration=project.cuts[i].duration
        part=replace(project,cuts=cuts,music="",layers=visible)
        info=part.validate()
        scale=min(1,640/max(dimensions))
        w,h=[max(2,round(x*scale/2)*2) for x in dimensions]
        target=Path(folder)/"short.mp4"
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            self._render(part,target,True,info,w,h,15,tmp)
        return target,max(0,min(position-left,probe(target)[2]-.07))

    def render(self,project,target,preview=False):
        info=project.validate()
        target=Path(target).absolute()
        if target.exists() or target.suffix.lower()!=".mp4":
            raise ValueError("Escolhe um nome MP4 novo. O original é preservado.")
        w,h=FORMATS[project.format] or info[project.cuts[0].path][:2]
        if project.format=="Original" and project.cuts[0].rotation in (90,270):
            w,h=h,w
        pixels=layers.SIZES[project.resolution]
        ratio=min(1,640/max(w,h)) if preview else (pixels/min(w,h) if pixels else 1)
        if max(w,h)*ratio>8192:
            raise ValueError("Escolhe uma resolução inferior para este formato.")
        w,h=[max(2,round(x*ratio/2)*2) for x in (w,h)]
        fps=15 if preview else project.fps
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            return self._render(project,target,preview,info,w,h,fps,tmp)

    def _render(self,project,target,preview,info,w,h,fps,tmp):
        args=["ffmpeg","-v","error","-nostdin","-filter_complex_threads","3"]
        graph=[]
        extra=[]
        stems = not preview and target is not None and separate_audio(project.cuts, info)
        for i,c in enumerate(project.cuts):
            args+=["-ss",str(c.start),"-t",str(c.end-c.start),"-threads","2","-protocol_whitelist","file,pipe","-i",c.path]
            scale="increase" if c.fill else "decrease"
            mask_index=None
            if c.key in (ai.PERSON,ai.BLUR):
                mask_index=len(project.cuts)+len(extra)
                extra.append(ai.source_args(c,c.start,c.end-c.start))
            src,pre=fx.prepare(c,i,info[c.path],graph,tmp,fps,preview,mask_index)
            pre+={0:[],90:["transpose=clock"],180:["hflip","vflip"],270:["transpose=cclock"]}[c.rotation]
            vf=pre+[
                f"scale={w}:{h}:force_original_aspect_ratio={scale}:force_divisible_by=2",
                f"crop=min(iw\\,{w}):min(ih\\,{h})",f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2","setsar=1"]
            if c.mirror:
                vf.append("hflip")
            vf.append(LOOKS[c.look])
            if (c.brightness,c.contrast,c.saturation)!=(0,1,1):
                vf.append(f"eq=brightness={c.brightness}:contrast={c.contrast}:saturation={c.saturation}")
            vf.extend(["setsar=1","format=yuv420p"])
            if c.stabilize:
                vf.append("deshake=search=less:edge=mirror")
            vf.extend(fx.filters(c,w,h))
            af=["asetpts=PTS-STARTPTS","aresample=48000","aformat=channel_layouts=stereo",
                *([] if self.bypass_unity_tempo and c.speed==1 else [f"atempo={c.speed}"]),
                f"volume={c.volume/100}","apad",f"atrim=duration={c.duration}"]
            if c.denoise:
                af.insert(2,"afftdn=nr=12:nf=-35")
            if c.fade:
                t=min(c.fade,c.duration/2)
                for chain,prefix in [(vf,"fade"),(af,"afade")]:
                    internal=prefix=="fade" and self.hard_picture_cuts
                    if not getattr(c,"elapsed",0) and (not internal or i==0):
                        chain.append(f"{prefix}=in:st=0:d={t}")
                    if not internal or i==len(project.cuts)-1:
                        chain.append(f"{prefix}=out:st={c.duration-t}:d={t}")
            if getattr(self,"editing",None) is not None:
                src=self.editing.segment(graph,i,src,vf,w,h,fps,c)
                vf=[]
            graph.append(src+",".join(vf+["settb=AVTB","setpts=PTS-STARTPTS"])+f"[v{i}]")
            audio=f"[{i}:a:{c.track-1}]" if info[c.path][3] else f"anullsrc=r=48000:cl=stereo:d={c.end-c.start},"
            graph.append(audio+",".join(af)+f"[a{i}]")
            if stems:
                for track in (2, 3):
                    stream = (f"[{i}:a:{track-1}]" if info[c.path][3] == 3 else
                              f"anullsrc=r=48000:cl=stereo:d={c.end-c.start},")
                    graph.append(stream+",".join(af)+f"[stem{track}_{i}]")
        if stems:
            join_stems(graph,project.cuts)
        for entry in extra:
            args.extend(entry)
        fx.join(graph,project.cuts)
        duration=list(fx.starts(project.cuts))[-1]+project.cuts[-1].duration
        video,audio=layers.compose(project,args,graph,tmp,w,h,fps,duration,len(extra))
        srt=project.srt()
        if srt:
            (Path(tmp)/"subs.ass").write_text(fx.animated(project,COLORS[project.color],w,h),"utf8")
            graph.append(f"[{video}]ass=subs.ass[sub]")
        (Path(tmp)/"filters.txt").write_text(";".join(graph),"utf8")
        args+=["-/filter_complex","filters.txt","-map","[sub]" if srt else f"[{video}]",
                   "-map",f"[{audio}]"]
        if stems:
            args += ["-map","[isolated2]","-map","[isolated3]"]
            for idx, name in enumerate(("Mistura","Streamplify","Jogo PS")):
                args += [f"-metadata:s:a:{idx}",f"handler_name={name}",
                         f"-disposition:a:{idx}","default" if idx==0 else "0"]
        if target is None:
            return self.stream(args,tmp,w,h,fps)
        args+=["-c:v","libx264","-threads","4",
                   "-crf","25" if preview else layers.QUALITY[project.quality],"-preset","ultrafast" if preview else "veryfast",
                   "-c:a","aac","-b:a","192k","-movflags","+faststart","render.mp4"]
        self.progress=(Path(tmp)/"progress.txt",list(fx.starts(project.cuts))[-1]+project.cuts[-1].duration)
        args[1:1]=["-progress","progress.txt"]
        if getattr(self,"amf",False) and "-c:v" in args:
            args[args.index("-c:v"):args.index("-c:a")]=["-c:v","h264_amf","-quality","quality","-b:v","14M"]
        self.run(args,tmp)
        out=Path(tmp)/"render.mp4"
        probe(out)
        if not self.cancelled.is_set():
            out.rename(target)
        else:
            raise InterruptedError("Cancelado.")
        return target





