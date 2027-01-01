"""Independent, project-time layers. No commands or filter strings from projects."""
from dataclasses import dataclass
from pathlib import Path
import os
import subprocess
import portrait_mask as ai
from PIL import Image, ImageFont, ImageDraw, ImageOps

ANIMATIONS=("Nenhuma","Subir","Esquerda","Direita","Flutuar","Saltar")
IMAGES = [".png",".jpg",".jpeg",".webp",".bmp"]
TINTS = {"Branco":"#ffffff","Amarelo":"#ffdc3f","Ciano":"#54e6f7","Vermelho":"#fd3756","Preto":"#090d15"}
FONTS = {"Segoe UI":"segoeuib.ttf","Arial":"arialbd.ttf","Impact":"impact.ttf","Consolas":"consolab.ttf"}
SIZES={"Projeto":0,"720p":720,"1080p":1080,"1440p":1440,"4K":2160}
QUALITY={"Económica":"24","Alta":"18","Máxima":"15"}


@dataclass
class Layer:
    kind:str
    start:float
    duration:float
    path:str=""
    text:str=""
    offset:float=0
    x:float=50
    y:float=50
    width:float=38
    opacity:float=100
    volume:float=100
    fade:float=0
    font:str="Segoe UI"
    tint:str="Branco"
    enabled:bool=True
    animation:str="Nenhuma"
    entrance:float=.55
    cutout:bool=False
    ai_start:float=0
    ai_end:float=0

    @property
    def title(self):
        return self.text if self.kind=="Texto" else Path(self.path).name

    def validate(self):
        from clip_render import media, check, VIDEO, AUDIO
        if self.kind not in ("Texto","Imagem","Vídeo","Áudio"):
            raise ValueError("Tipo de camada inválido.")
        if self.kind=="Texto":
            if not isinstance(self.text,str) or not self.text.strip() or len(self.text)>400:
                raise ValueError("Escreve um título de 1 a 400 caracteres.")
        else:
            media(self.path,{"Vídeo":VIDEO,"Áudio":AUDIO+VIDEO,"Imagem":IMAGES}[self.kind])
        if self.font not in FONTS or self.tint not in TINTS or type(self.enabled)!=bool:
            raise ValueError("Verifica o estilo e a visibilidade da camada.")
        check(self.start,0,86400)
        check(self.duration,.05,86400)
        check(self.offset,0,86400)
        check(self.fade,0,10)
        check(self.entrance,.1,10)
        check(self.ai_start,0,86400)
        check(self.ai_end,0,172800)
        if self.animation not in ANIMATIONS or type(self.cutout)!=bool or (self.cutout and self.kind!="Vídeo"):
            raise ValueError("Animação ou recorte inválido.")
        check(self.volume,0,300)
        check(self.opacity,0,100)
        check(self.width,1,200)
        check(self.x,0,100)
        check(self.y,0,100)


def audio_duration(path):
    from clip_render import FLAGS
    data=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-select_streams","a:0",
                         "-show_entries","stream=codec_type:format=duration","-of","csv=p=0",path],
                        capture_output=True,timeout=12,creationflags=FLAGS)
    lines=data.stdout.decode().splitlines()
    if data.returncode or "audio" not in lines:
        raise ValueError("Não foi encontrada uma faixa de áudio.")
    return float(lines[-1])


def title_image(layer):
    font=ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts"/FONTS[layer.font]),100)
    lines=[]
    line=""
    for word in layer.text.split():
        if line and font.getlength(line+" "+word)>1850:
            lines.append(line)
            line=""
        line=(line+" "+word).strip()
    lines.append(line)
    text="\n".join(lines)
    draw=ImageDraw.Draw(Image.new("RGBA",(1,1)))
    x,y,r,b=draw.multiline_textbbox((0,0),text,font=font,align="center",stroke_width=5)
    if (r-x)*(b-y)>16000000:
        raise ValueError("Encurta o título.")
    img=Image.new("RGBA",(r-x+10,b-y+10))
    ImageDraw.Draw(img).multiline_text((5-x,5-y),text,font=font,fill=TINTS[layer.tint],align="center",
                                         stroke_width=5,stroke_fill="#12131c")
    return img


def compose(p,args,graph,tmp,w,h,fps,duration,extra=0):
    from clip_render import probe
    video="video"
    audio=["audio"]
    index=len(p.cuts)+extra
    for i,layer in enumerate(p.layers):
        if not layer.enabled or layer.start>=duration:
            continue
        length=min(layer.duration,duration-layer.start)
        source=layer.path
        still=layer.kind in ("Imagem","Texto")
        sound=layer.kind=="Áudio"
        if still:
            source=f"layer{i}.png"
            if layer.kind=="Texto":
                image=title_image(layer)
            else:
                with Image.open(layer.path) as raw:
                    image=ImageOps.exif_transpose(raw).convert("RGBA")
            image.thumbnail((w*2,h*2),Image.Resampling.LANCZOS)
            image.save(Path(tmp)/source)
            args+=["-loop","1","-framerate",str(fps)]
        else:
            args+=["-ss",str(layer.offset)]
        args+=["-t",str(length),"-threads","1","-protocol_whitelist","file,pipe","-i",source]
        fade=min(length/2,layer.fade)
        if not sound:
            width=max(2,round(w*layer.width/200)*2)
            source_label=f"[{index}:v:0]"
            if layer.cutout:
                args+=ai.source_args(layer,layer.offset,length)
                iw,ih=probe(layer.path)[:2]
                graph.append(f"[{index+1}:v]scale={iw}:{ih}:flags=bilinear,setsar=1,format=gray[la{i}]")
                graph.append(f"{source_label}[la{i}]alphamerge[isolated{i}]")
                source_label=f"[isolated{i}]"
            vf=[f"scale={width}:{h*2}:force_original_aspect_ratio=decrease",
                "setsar=1","format=rgba",f"colorchannelmixer=aa={layer.opacity/100}"]
            elapsed=getattr(layer,"elapsed",0)
            if fade:
                if not elapsed:
                    vf.append(f"fade=in:d={fade}:alpha=1")
                vf.append(f"fade=out:st={length-fade}:d={fade}:alpha=1")
            vf.append(f"setpts=PTS-STARTPTS+{layer.start}/TB")
            graph.append(source_label+",".join(vf)+f"[overlay{i}]")
            t=f"(t-{layer.start}+{elapsed})"
            ease=f"pow(1-clip({t}/{layer.entrance},0,1),3)"
            x=f"W*{layer.x/100}-w/2"
            y=f"H*{layer.y/100}-h/2"
            if layer.animation=="Subir":
                y+=f"+H*{ease}"
            elif layer.animation=="Esquerda":
                x+=f"-W*{ease}"
            elif layer.animation=="Direita":
                x+=f"+W*{ease}"
            elif layer.animation=="Flutuar":
                y+=f"+.045*H*sin(PI*{t}/{layer.entrance})"
            elif layer.animation=="Saltar":
                y+=f"-H*.2*abs(sin(PI*{t}*3/{layer.entrance}))*{ease}"
            graph.append(f"[{video}][overlay{i}]overlay=x='{x}':y='{y}':"
                         f"enable='gte(t,{layer.start})*lt(t,{layer.start+length})':eof_action=pass:repeatlast=0[vfx{i}]")
            video=f"vfx{i}"
        if layer.volume and (sound or (layer.kind=="Vídeo" and probe(layer.path)[3])):
            af=["asetpts=PTS-STARTPTS","aresample=48000","aformat=channel_layouts=stereo",f"volume={layer.volume/100}"]
            if fade:
                af.extend([f"afade=in:d={fade}",f"afade=out:st={length-fade}:d={fade}"])
            af.append(f"adelay={round(layer.start*1000)}:all=1")
            graph.append(f"[{index}:a:0]"+",".join(af)+f"[sound{i}]")
            audio.append(f"sound{i}")
        index+=1+int(layer.cutout)
    if p.music:
        args+=["-stream_loop","-1","-ss",str(getattr(p,"music_start",0)%audio_duration(p.music)),"-protocol_whitelist","file,pipe","-i",p.music]
        graph.append(f"[{index}:a:0]aresample=48000,volume={p.mix/100},atrim=duration={duration}[bed]")
        if p.duck and hasattr(p,"voice_envelope"):
            from editing_director import duck_filter
            graph.append("[bed]"+duck_filter(p.voice_envelope)+"[quiet]")
            audio.append("quiet")
        elif p.duck:
            graph.extend(["[audio]asplit[main][side]","[bed][side]sidechaincompress=threshold=0.035:ratio=8:attack=15:release=450[quiet]"])
            audio[0]="main"
            audio.append("quiet")
        else:
            audio.append("bed")
    if len(audio)>1:
        graph.append("".join(f"[{name}]" for name in audio)+f"amix=inputs={len(audio)}:duration=first:normalize=0,alimiter=limit=0.96:latency=1[out]")
        return video,"out"
    return video,"audio"

