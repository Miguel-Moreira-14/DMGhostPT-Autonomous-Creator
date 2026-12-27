"""Local DirectShow acquisition. No device is opened by enumeration."""
from dataclasses import dataclass
from datetime import datetime
from contextlib import nullcontext
from pathlib import Path
import queue
import re
import subprocess
import threading
import time
import uuid

from clip_render import FLAGS, probe

WIDTH, HEIGHT = 384, 216
MODES = {"Automático": None, "HD 720p": "1280x720", "Full HD 1080p": "1920x1080"}


@dataclass(frozen=True)
class Device:
    name: str
    source: str


def parse_devices(text):
    devices = {"audio": [], "video": []}
    pending = None
    for line in text.splitlines():
        match = re.search(r'"(.+)" \((video|audio)\)', line)
        if match:
            name, kind = match.groups()
            group = devices[kind]
            count = sum(d.name == name or d.name.startswith(name+"  ·  ") for d in group)
            label = name if not count else f"{name}  ·  {count+1}"
            group.append(Device(label, name))
            pending = group
            continue
        alt = re.search(r'Alternative name "(.+)"', line)
        if alt and pending:
            pending[-1] = Device(pending[-1].name, alt[1])
            pending = None
    return devices


def devices():
    result = subprocess.run(["ffmpeg","-hide_banner","-list_devices","true","-f","dshow","-i","dummy"],
                            capture_output=True, timeout=12, creationflags=FLAGS)
    return parse_devices(result.stderr.decode("utf8","replace"))


PORTRAIT="Rosto · pouca luz"
PORTRAIT_30="Rosto · 30 FPS"
PROFILES=("30 FPS · pouca luz","30 FPS · normal","Original",PORTRAIT,PORTRAIT_30)
MANUAL=(*PROFILES[:2],PORTRAIT_30)
LEVELS=("Suave","Equilibrado","Forte")


def lighting(profile,level="Equilibrado"):
    # Convert the full-range MJPEG once. Keep the low-end toe separate
    # from midtone lift, so the sensor black floor is not lifted to grey.
    if profile not in (PORTRAIT,PORTRAIT_30,PROFILES[0]):
        return ""
    if profile==PORTRAIT_30:
        # W8GS at gamma 160 has a black floor around 40/255.
        curve=("scale=in_range=full:out_range=tv,format=yuv420p,hqdn3d=5:6:5:7,"
               "curves=all='0/0 0.145/0.009 0.157/0.066 0.192/0.149 0.24/0.345 0.29/0.566 0.34/0.696 0.48/0.817 0.75/0.93 1/1':interp=pchip,"
               "format=yuv420p,eq=saturation=1.02:gamma_g=0.978:gamma_b=1.005,gradfun=strength=2.6:radius=16")
    elif profile==PORTRAIT:
        curve="scale=in_range=full:out_range=tv,format=yuv420p,hqdn3d=5:6:6:7,curves=all='0/0 0.024/0.018 0.048/0.068 0.08/0.18 0.16/0.404 0.25/0.566 0.45/0.76 0.75/0.925 1/1':interp=pchip,format=yuv420p,eq=saturation=0.86:gamma_g=1.012:gamma_b=0.98"
    else:
        curve=("scale=in_range=full:out_range=tv,format=yuv420p,hqdn3d=3:3:4:4,"
               "lutyuv=y='16+219*18*clip(val-22,0,213)/(213+17*clip(val-22,0,213))',eq=saturation=1.6")
    extra={"Suave":",eq=gamma=0.76","Equilibrado":"","Forte":",eq=gamma=1.32"}
    return curve+extra[level]



def is_w8gs(camera):
    return camera.name.split("  ·  ")[0]=="Streaming Camera W8GS"


def inputs(camera, mic, mode,profile="Original"):
    args = ["-f","dshow","-rtbufsize","128M"]
    if is_w8gs(camera) and profile in MANUAL:
        args+=["-vcodec","mjpeg","-video_size",MODES[mode] or "1920x1080","-framerate","30"]
        if mic:
            args+=["-audio_buffer_size","60"]
    elif is_w8gs(camera) and profile==PORTRAIT:
        args+=["-vcodec","mjpeg","-video_size",MODES[mode] or "1920x1080"]
        if mic:
            args+=["-audio_buffer_size","60"]
    elif MODES[mode]:
        args += ["-video_size", MODES[mode]]
    source = "video="+camera.source
    if mic:
        source += ":audio="+mic.source
    return args+["-i",source]


def destination(folder):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    return folder / ("Teleponto "+datetime.now().strftime("%Y-%m-%d %H-%M-%S")+" "+uuid.uuid4().hex[:6]+".mp4")


class Capture:
    def __init__(self, source, target=None, audio=None, camera=None, profile="Original", normalize=True, level="Equilibrado"):
        self.camera=camera
        self.profile=profile if camera and is_w8gs(camera) and profile in PROFILES else "Original"
        self.normalize=normalize
        self.level=level
        self.target=target
        self.frames=queue.Queue(1)
        self.finished=queue.Queue()
        self.stop_event=threading.Event()
        self.source=source
        self.audio=audio
        self.started=None

    def settings(self):
        if self.profile not in MANUAL:
            return nullcontext()
        from w8gs_control import temporary
        return temporary(self.camera.source,self.profile in (PROFILES[0],PORTRAIT_30),
                         portrait=self.profile==PORTRAIT_30)

    def command(self):
        cmd=["ffmpeg","-hide_banner","-nostats","-loglevel","error","-n",*self.source]
        # The portrait profile keeps native sample times, without frame duplication.
        fixed=self.profile in PROFILES[:2]
        light=lighting(self.profile,self.level)
        if light:
            light+=","
        # Drop the same warm-up interval from both streams and the live monitor.
        warmup="trim=start=1,setpts=PTS-1/TB," if self.profile!="Original" else ""
        if self.target:
            video=warmup+("fps=30," if fixed else "")+light+"pad=ceil(iw/2)*2:ceil(ih/2)*2"
            cmd+=["-map","0:v:0","-c:v","libx264","-preset","veryfast","-threads","4",
                  "-crf","19","-pix_fmt","yuv420p","-vf",video,"-bf","0",
                  "-g","30","-fps_mode","cfr" if fixed else "vfr"]
            if self.audio:
                af="aresample=async=1:first_pts=0"
                if warmup:
                    af+=",atrim=start=1,asetpts=PTS-1/TB"
                if self.normalize:
                    af+=(",highpass=f=70,dynaudnorm=f=150:g=7:p=0.82:m=8:r=0.13:b=1:t=0.012"
                         ",alimiter=limit=0.85:level=0:latency=1")
                cmd+=["-map",self.audio,"-c:a","aac","-b:a","160k","-af",af]
            # Delay the first MP4 header so AAC priming does not stretch frame 1.
            flags="frag_keyframe+delay_moov+default_base_moof" if warmup else "frag_keyframe+empty_moov+default_base_moof"
            cmd+=["-movflags",flags,str(self.target)]
        cmd+=["-map","0:v:0","-an","-vf",
              f"{warmup}fps=10,{light}scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1",
              "-pix_fmt","rgb24","-c:v","rawvideo","-f","rawvideo","pipe:1"]
        return cmd

    def start(self):
        threading.Thread(target=self._run,daemon=True).start()

    def stop(self):
        self.stop_event.set()

    def _watch(self,proc):
        deadline=time.monotonic()+15
        while proc.poll() is None and not self.stop_event.wait(.1):
            if self.started is None and time.monotonic()>deadline:
                self.timeout=True
                break
        if proc.poll() is not None:
            return
        try:
            proc.stdin.write(b"q\n")
            proc.stdin.flush()
        except (OSError,ValueError):
            pass
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.timeout=True
            proc.terminate()

    def _run(self):
        self.timeout=False
        result=None
        error=""
        try:
            if self.stop_event.is_set():
                return
            with self.settings(), subprocess.Popen(self.command(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,creationflags=FLAGS) as proc:
                busy=threading.Event()
                def drain():
                    for line in proc.stderr:
                        if b"could not run graph" in line.lower() or b"device already in use" in line.lower():
                            busy.set()
                log=threading.Thread(target=drain,daemon=True)
                log.start()
                watcher=threading.Thread(target=self._watch,args=(proc,),daemon=True)
                watcher.start()
                size=WIDTH*HEIGHT*3
                while True:
                    data=proc.stdout.read(size)
                    if len(data)!=size:
                        break
                    if self.started is None:
                        self.started=time.monotonic()
                    if self.frames.empty():
                        self.frames.put_nowait(data)
                code=proc.wait()
                log.join()
                watcher.join()
            if self.timeout:
                raise RuntimeError("Sem resposta da câmara. Verifica a ligação e as permissões no Windows.")
            if busy.is_set():
                raise RuntimeError("Não foi possível iniciar a captura. A câmara ou o microfone podem estar em uso no OBS ou noutra aplicação. Liberta o dispositivo ou escolhe outra fonte.")
            if code or not self.stop_event.is_set():
                raise RuntimeError("Captura interrompida. Verifica a câmara, o microfone, o espaço livre e se outro programa usa a fonte. Experimenta Automático.")
            if self.target:
                w,h,duration,tracks=probe(self.target)
                if duration<=0 or (self.audio and not tracks):
                    raise RuntimeError("A gravação não tem a duração ou a faixa de áudio esperada.")
                result=self.target
        except Exception as exc:
            error=str(exc)
        finally:
            if error and self.target and self.target.exists():
                error+=f" Ficheiro a verificar: {self.target}"
            self.finished.put((result,error))

