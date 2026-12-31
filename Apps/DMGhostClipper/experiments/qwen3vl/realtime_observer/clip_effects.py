"""Editor effects expressed in source coordinates and seconds."""
from pathlib import Path
import math
import portrait_mask as ai
import subprocess
from PIL import Image, ImageChops, ImageStat, ImageDraw, ImageFilter, ImageOps

TRANSITIONS={"Corte":None,"Dissolver":"fade","Deslizar":"slideleft","Cortina":"wiperight",
             "Círculo":"circleopen","Pixelizar":"pixelize","Preto":"fadeblack","Branco":"fadewhite"}
STYLES=("Estática","Palavra pop","Realce")
MASKS=("Sem máscara","Elipse","Retângulo","Desfocar fora","Desfocar alvo")
KEYS=("Desligado","Verde","Azul","Cor escolhida","Fundo fixo",ai.PERSON,ai.BLUR)
MOVES=("Nenhuma","Aproximar","Afastar","Panorâmica","Impacto","Flutuar")
EASING=("Linear","Suave","Acelerar","Travar")
EFFECTS=("Nenhum","Vinheta","Filme","Sonho","Néon","Aberração RGB","Nitidez","Desfocar","Retro","Esboço","Frio","Quente")


def filters(c,w,h):
    s=c.strength/100
    if not s:
        return []
    shift=max(1,int(w*.009*s))
    effects={
        "Nenhum":[],
        "Vinheta":[f"vignette=angle={s*1.14}"],
        "Filme":[f"noise=alls={int(18*s)}:allf=t+u",f"vignette=angle={s*.9}"],
        "Sonho":[f"gblur=sigma={s*2}",f"eq=brightness={s*.09}:saturation={1-s*.35}"],
        "Néon":[f"eq=contrast={1+.38*s}:saturation={1+1.6*s}",f"unsharp=5:5:{s*1.1}"],
        "Aberração RGB":[f"rgbashift=rh={shift}:bh={-shift}"],
        "Nitidez":[f"unsharp=5:5:{s*1.9}"],
        "Desfocar":[f"gblur=sigma={max(.1,s*w/45)}"],
        "Retro":[f"eq=gamma={1+s*.45}:saturation={1-s*.62}",f"colorbalance=rm={.25*s}:bm={-.22*s}"],
        "Esboço":[f"edgedetect=low={.02+.08*(1-s)}:high=0.25:mode=colormix"],
        "Frio":[f"colorbalance=rm={-.2*s}:bm={.23*s}"],
        "Quente":[f"colorbalance=rm={.24*s}:bm={-.2*s}"]}
    return effects[c.effect]

BACKS={"Preto":"black","Branco":"white","Verde":"0x00ff00","Azul":"0x103860","Roxo":"0x442050"}


def overlap(cuts,i):
    if i+1>=len(cuts) or cuts[i].transition=="Corte":
        return 0
    d=min(cuts[i].seconds,cuts[i].duration*.45,cuts[i+1].duration*.45)
    return round(d,4) if d>=.08 else 0


def starts(cuts):
    t=0
    for i,c in enumerate(cuts):
        yield t
        t+=c.duration-overlap(cuts,i)


def join(graph,cuts):
    if not any(overlap(cuts,i) for i in range(len(cuts))):
        graph.append("".join(f"[v{i}][a{i}]" for i in range(len(cuts)))+
                     f"concat=n={len(cuts)}:v=1:a=1[video][audio]")
        return
    for i,t in enumerate(starts(cuts)):
        if not i:
            continue
        v,a=("v0","a0") if i==1 else (f"mixv{i-1}",f"mixa{i-1}")
        out,track=("video","audio") if i==len(cuts)-1 else (f"mixv{i}",f"mixa{i}")
        d=overlap(cuts,i-1)
        if d:
            effect=TRANSITIONS[cuts[i-1].transition]
            graph.append(f"[{v}][v{i}]xfade=transition={effect}:duration={d}:offset={t:.6f}[{out}]")
            graph.append(f"[{a}][a{i}]acrossfade=d={d}[{track}]")
        else:
            graph.append(f"[{v}][{a}][v{i}][a{i}]concat=n=2:v=1:a=1[{out}][{track}]")


def stamp(t):
    s,cs=divmod(round(100*t),100)
    return f"{s//3600}:{s//60%60:02}:{s%60:02}.{cs:02}"


def animated(project,color,w,h):
    margin={"Alta":510,"Média":320,"Baixa":70,"Automática":142 if h>w else 85}[project.subtitle_position]
    header=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {round(720*w/h)}
PlayResY: 720
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{project.subtitle_font},{int(project.size*2)},{color},&H00ffffff,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{project.subtitle_outline},1,2,16,16,{margin},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def clean(s):
        return s.replace("\\","＼").replace("{","(").replace("}",")").replace("\n"," ").replace("\r"," ")
    def line(a,b,text):
        return f"Dialogue: 0,{stamp(a)},{stamp(max(a+.01,b))},Main,,0,0,0,,{text}\n"
    events=[]
    for offset,c in zip(starts(project.cuts),project.cuts):
        upper={tuple(x) for x in c.upper_words} if c.style=="Realce" else set()
        for lane in ([False,True] if upper else [False]):
            position=""
            if upper:
                y=720-margin
                if lane and any((a,word) not in upper and a<d+.35 and b>t-.35
                                for a,b,word in c.captions for t,d,other in c.captions if (t,other) in upper):
                    y=max(95,y-96)
                position=r"{\pos("+str(round(360*w/h))+","+str(y)+")}"
            words=[]
            for a,b,text in sorted(c.captions):
                if ((a,text) in upper)!=lane or a>=c.end or b<=c.start or not text.strip():
                    continue
                t=offset+(max(a,c.start)-c.start)/c.speed
                end=offset+(min(b,c.end)-c.start)/c.speed
                if c.style=="Estática":
                    events.append(line(t,end,clean(text)))
                    continue
                parts=clean(text).split()
                dt=(end-t)/len(parts)
                words.extend((t+j*dt,t+(j+1)*dt,word) for j,word in enumerate(parts))
            if c.style=="Palavra pop":
                for a,b,word in words:
                    text=r"{\fscx74\fscy74\t(0,85,\fscx112\fscy112)\t(85,150,\fscx100\fscy100)\fad(18,30)}"+word
                    events.append(line(a,b,position+text))
                continue
            groups=[]
            for word in words:
                if (not groups
                        or word[0]-groups[-1][-1][1]>=.4-1e-6
                        or groups[-1][-1][2].endswith((".","!","?","…"))):
                    groups.append([])
                groups[-1].append(word)
            white=r"{\1c&HFFFFFF&\3c&H101010&}"
            active=r"{\1c&HFFFFFF&\3c&HD32B71&\bord3.5\shad1}"
            chunks=[]
            for phrase in groups:
                # Balance five-word phrases as 3+2 instead of leaving a word alone.
                while phrase:
                    count=3 if len(phrase)==5 else 4
                    group,phrase=phrase[:count],phrase[count:]
                    chunks.append(group)
            for group in chunks:
                for i,(a,b,_) in enumerate(group):
                    following=group[i+1][0] if i+1<len(group) else b
                    b=min(b,following)
                    text=" ".join((active if j==i else white)+word+r"{\rMain}"
                                  for j,(_,_,word) in enumerate(group))
                    if b>a:
                        events.append(line(a,b,position+text))
                    if following-b>=.01:
                        events.append(line(b,following,position+white+" ".join(w for _,_,w in group)))
    return header+"".join(events)


def at(keys,t):
    if t<=keys[0][0]:
        return keys[0][1:]
    for left,right in zip(keys,keys[1:]):
        if t<=right[0]:
            f=(t-left[0])/(right[0]-left[0])
            return [a+(b-a)*f for a,b in zip(left[1:],right[1:])]
    return keys[-1][1:]


def curve(c,index,var):
    keys=c.keys
    if not keys:
        return str((0,c.cx,c.cy,c.zoom)[index])
    points=[(0,at(keys,c.start)[index-1])]
    points.extend(((k[0]-c.start)/c.speed,k[index]) for k in keys if c.start<k[0]<c.end)
    points.append((c.duration,at(keys,c.end)[index-1]))
    # Balanced branches keep the parser depth bounded for long tracks.
    def expr(lo,hi):
        a,x=points[lo]
        b,y=points[hi]
        if hi==lo+1:
            if x==y:
                return f"{x:.6f}"
            u=f"clip(({var}-{a:.7f})/{b-a:.9f},0,1)"
            u={"Linear":u,"Suave":f"(.5-.5*cos(PI*{u}))","Acelerar":f"pow({u},2)","Travar":f"(1-pow(1-{u},2))"}[c.easing]
            return f"({x:.6f}+({y-x:.6f})*{u})"
        mid=(lo+hi)//2
        return f"if(lt({var},{points[mid][0]:.7f}),{expr(lo,mid)},{expr(mid,hi)})"
    return expr(0,len(points)-1)


def prepare(c,i,info,graph,folder,fps,preview,mask_index=None):
    sw,sh=info[:2]
    factor=min(1,768/max(sw,sh)) if preview else 1
    w,h=[max(2,round(v*factor/2)*2) for v in (sw,sh)]
    src=f"[{i}:V:0]"
    base=f"setpts=(PTS-STARTPTS)/{c.speed},fps={fps}"
    if c.interpolate and c.speed<1 and not preview and min(sw,sh)>=64 and c.end-c.start>=.25:
        base=(f"settb=AVTB,setpts=(PTS-STARTPTS)/{c.speed},tpad=stop_mode=clone:stop_duration=0.25,"
              f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
              f"trim=duration={c.duration}")
    if c.mask=="Sem máscara" and c.key=="Desligado" and not c.keys and c.zoom==1 and c.animation=="Nenhuma":
        return src,[base]
    graph.append(f"{src}{base},scale={w}:{h},setsar=1,format=yuv420p[raw{i}]")
    src=f"[raw{i}]"
    def background(name):
        if c.backdrop:
            filename=f"{name}{i}.png"
            with Image.open(c.backdrop) as image:
                photo=ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"),(w,h))
                photo.save(Path(folder)/filename)
            graph.append(f"movie={filename},loop=loop=-1:size=1:start=0,setpts=N/({fps}*TB),fps={fps},trim=duration={c.duration:.8f},setsar=1,format=yuv420p[{name}{i}]")
        else:
            graph.append(f"color=c={BACKS[c.back]}:s={w}x{h}:r={fps}:d={c.duration:.8f}[{name}{i}]")
    if mask_index is not None:
        graph.append(f"[{mask_index}:v]setpts=(PTS-STARTPTS)/{c.speed},fps={fps},scale={w}:{h}:flags=bilinear,setsar=1,format=gray[alpha{i}]")
        if c.key==ai.BLUR:
            graph.append(f"{src}split[person{i}][room{i}]")
            graph.append(f"[room{i}]gblur=sigma={max(4,w/65)}[bg{i}]")
            src=f"[person{i}]"
        else:
            background("bg")
        graph.append(f"{src}[alpha{i}]alphamerge[personA{i}]")
        graph.append(f"[bg{i}][personA{i}]overlay=shortest=1:format=auto,format=yuv420p[cut{i}]")
        src=f"[cut{i}]"
    elif c.key!="Desligado":
        background("bg")
        if c.key=="Fundo fixo":
            filt=f"format=yuva444p,backgroundkey=threshold=1:similarity={c.tolerance}:blend=0.04"
        else:
            color={"Verde":"00ff00","Azul":"0000ff"}.get(c.key,c.keycolor)
            filt=f"format=rgba,colorkey=0x{color}:{c.tolerance}:0.06"
        graph.append(f"{src}{filt}[key{i}]")
        graph.append(f"[bg{i}][key{i}]overlay=shortest=1:format=auto,format=yuv420p[cut{i}]")
        src=f"[cut{i}]"
    if c.mask!="Sem máscara":
        mw,mh=max(4,round(w*c.mw/100)),max(4,round(h*c.mh/100))
        img=Image.new("L",(mw,mh))
        draw=ImageDraw.Draw(img)
        shape=draw.rectangle if c.mask=="Retângulo" else draw.ellipse
        shape((0,0,mw-1,mh-1),fill=255)
        if c.feather:
            pad=math.ceil(c.feather*min(mw,mh)/100)
            temp=Image.new("L",(mw+pad*4,mh+pad*4))
            temp.paste(img,(pad*2,pad*2))
            img=temp.filter(ImageFilter.GaussianBlur(pad))
        img.save(Path(folder)/f"mask{i}.png")
        graph.append(f"color=black:s={w}x{h}:r={fps}:d={c.duration:.8f},format=gray[black{i}]")
        graph.append(f"movie=mask{i}.png,format=gray[patch{i}]")
        x,y=curve(c,1,"t"),curve(c,2,"t")
        graph.append(f"[black{i}][patch{i}]overlay=x='W*({x})/100-w/2':y='H*({y})/100-h/2':format=rgb,format=gbrp[mask{i}]")
        if c.mask.startswith("Desfocar"):
            graph.append(f"{src}split[base{i}][copy{i}]")
            graph.append(f"[copy{i}]gblur=sigma={max(4,min(w,h)/32)}[blur{i}]")
            first,second=f"[blur{i}]",f"[base{i}]"
            if c.mask=="Desfocar alvo":
                first,second=second,first
        else:
            background("matte")
            first,second=f"[matte{i}]",src
        graph.append(f"{first}format=gbrp[under{i}]")
        graph.append(f"{second}format=gbrp[over{i}]")
        graph.append(f"[under{i}][over{i}][mask{i}]maskedmerge,format=yuv420p[masked{i}]")
        src=f"[masked{i}]"
    filters=["setsar=1"]
    if c.zoom>1 or any(k[3]>1 for k in c.keys) or c.animation!="Nenhuma":
        x,y,z=[curve(c,k,"ot") for k in (1,2,3)]
        elapsed=getattr(c,"elapsed",0)
        duration=getattr(c,"full_duration",c.duration+elapsed)
        t=f"(ot+{elapsed})"
        u=f"(.5-.5*cos(PI*{t}/{duration}))"
        strength=c.strength/100
        if c.animation=="Panorâmica":
            x=f"(100*{u})"
        if c.animation=="Flutuar":
            x=f"({x}+5*sin({t}*2))"
            y=f"({y}+4*cos({t}*2))"
        amount={"Nenhuma":"0","Aproximar":f".4*{u}","Afastar":f".4*(1-{u})",
                "Panorâmica":".35","Flutuar":".24","Impacto":f".6*exp(-5*{t})"}[c.animation]
        z=f"(({z})*(1+{strength}*{amount}))"
        filters.append(f"zoompan=z='{z}':x='iw*({x})/100-iw/zoom/2':y='ih*({y})/100-ih/zoom/2':d=1:s={w}x{h}:fps={fps}")
    return src,filters


def track(job,c,start,x,y,flags):
    """Match a selected textured patch on local grayscale frames. Stop on lost target."""
    w,h=256,144
    px,py=round(w*x/100),round(h*y/100)
    r=9
    if not r<=px<=w-r or not r<=py<=h-r:
        raise ValueError("Seleciona um alvo mais afastado da margem.")
    cmd=["ffmpeg","-v","error","-nostdin","-ss",str(start),"-t",str(c.end-start),
         "-protocol_whitelist","file,pipe","-i",c.path,"-an","-vf",f"fps=10,scale={w}:{h}",
         "-pix_fmt","gray","-f","rawvideo","-"]
    rows=[]
    lost=False
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=flags) as proc:
        job.process=proc
        try:
            while not job.cancelled.is_set():
                raw=proc.stdout.read(w*h)
                if len(raw)<w*h:
                    break
                frame=Image.frombytes("L",(w,h),raw)
                def patch(a,b):
                    return frame.crop((a-r,b-r,a+r,b+r))
                if not rows:
                    ref=patch(px,py)
                    if ImageStat.Stat(ref).stddev[0]<12:
                        raise ValueError("Escolhe uma zona do alvo com mais contraste.")
                else:
                    def search(cx,cy,reach,step):
                        best=(1e9,px,py)
                        for a in range(cx-reach,cx+reach+1,step):
                            for b in range(cy-reach,cy+reach+1,step):
                                if r<=a<=w-r and r<=b<=h-r:
                                    diff=ImageChops.difference(patch(a,b),ref)
                                    score=sum(diff.tobytes())/(4*r*r)+.13*math.hypot(a-px,b-py)
                                    best=min(best,(score,a,b))
                        return best
                    _,a,b=search(px,py,12,3)
                    score,a,b=search(a,b,2,1)
                    if score>32:
                        lost=True
                        break
                    px,py=a,b
                rows.append([round(start+len(rows)/10,5),round(px*100/w,3),round(py*100/h,3),c.zoom])
        finally:
            if proc.poll() is None:
                proc.terminate()
            job.process=None
    if job.cancelled.is_set():
        raise InterruptedError("Tracking cancelado.")
    if len(rows)<2:
        raise ValueError("Não foi possível seguir o alvo. Escolhe outra zona ou instante.")
    keys=[rows[0]]
    for i in range(1,len(rows)-1):
        if rows[i-1][1:]!=rows[i][1:] or rows[i][1:]!=rows[i+1][1:]:
            keys.append(rows[i])
    return keys+[rows[-1]],lost

