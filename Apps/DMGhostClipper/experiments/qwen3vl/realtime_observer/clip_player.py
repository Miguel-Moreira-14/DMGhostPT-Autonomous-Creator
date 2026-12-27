"""Preview live FFmpeg output via an interleaved AVI pipe. No intermediate movie."""
import ctypes as ct
from collections import deque
from dataclasses import replace
from pathlib import Path
import struct
import subprocess
import tempfile
import time
from PIL import Image
from clip_render import FLAGS, FORMATS, Job
import clip_effects as fx


class Header(ct.Structure):
    _fields_=[("data",ct.c_void_p),("size",ct.c_uint32),("recorded",ct.c_uint32),
              ("user",ct.c_size_t),("flags",ct.c_uint32),("loops",ct.c_uint32),
              ("next",ct.c_void_p),("reserved",ct.c_size_t)]


class Audio:
    """Bounded PCM buffers via Windows waveOut. No system volume changes."""
    def __init__(self):
        self.buffers=deque()
        self.api=ct.WinDLL("winmm")
        self.handle=ct.c_void_p()
        fmt=struct.pack("<HHIIHHH",1,2,48000,192000,4,16,0)
        if self.api.waveOutOpen(ct.byref(self.handle),-1,fmt,0,0,0):
            raise OSError("Sem saída de áudio disponível. Ativa a pré-visualização sem som.")

    def free(self):
        while self.buffers and self.buffers[0][0].flags & 1:
            h,buf=self.buffers[0]
            if self.api.waveOutUnprepareHeader(self.handle,ct.byref(h),ct.sizeof(h)):
                break
            self.buffers.popleft()

    def feed(self,data):
        self.free()
        buf=ct.create_string_buffer(data)
        h=Header(ct.addressof(buf),len(data))
        if self.api.waveOutPrepareHeader(self.handle,ct.byref(h),ct.sizeof(h)):
            raise OSError("Falha ao preparar o som.")
        self.buffers.append((h,buf))
        if self.api.waveOutWrite(self.handle,ct.byref(h),ct.sizeof(h)):
            h.flags|=1
            raise OSError("Falha na saída de som.")

    def close(self):
        self.api.waveOutReset(self.handle)
        self.free()
        self.api.waveOutClose(self.handle)


def chunks(stream):
    header=bytearray()
    while not header.endswith(b"movi"):
        part=stream.read(1)
        if not part or len(header)>65536:
            raise ValueError("Não foi possível iniciar a pré-visualização.")
        header+=part
    while True:
        chunk=stream.read(8)
        if not chunk:
            return
        tag,n=struct.unpack("<4sI",chunk)
        if n>16*1024*1024:
            raise ValueError("Bloco de pré-visualização inválido.")
        buf=stream.read(n+n%2)
        if len(buf)<n:
            raise EOFError("Pré-visualização interrompida.")
        if n and tag in (b"00dc",b"00db",b"01wb"):
            yield tag==b"01wb",buf[:n]


def seek_project(p,t):
    # Seek the first active input; retain the handles required by transitions.
    starts=list(fx.starts(p.cuts))
    i=next((k for k,c in enumerate(p.cuts) if t<starts[k]+c.duration),len(starts)-1)
    first=p.cuts[i]
    keep=max(.25,fx.overlap(p.cuts,i)/.45,first.fade*2)
    shift=max(0,min(t-starts[i],first.duration-keep))
    if first.key=="Fundo fixo":
        shift=0
    base=starts[i]+shift
    first=replace(first,start=first.start+shift*first.speed)
    first.elapsed=shift
    visible=[]
    for layer in p.layers:
        if layer.start+layer.duration<=base or not layer.enabled:
            continue
        consumed=max(0,base-layer.start)
        item=replace(layer,start=max(0,layer.start-base),duration=layer.duration-consumed,
                     offset=layer.offset+consumed)
        item.elapsed=consumed
        visible.append(item)
    part=replace(p,cuts=[first,*p.cuts[i+1:]],layers=visible)
    part.music_start=base
    return part,t-base


class Player(Job):
    def __init__(self,emit,mute=False):
        super().__init__()
        self.emit=emit
        self.mute=mute
        self.shown=self.dropped=0
        self.latency=None
        self.started=None

    def play(self,p,t):
        self.started=time.monotonic()
        info=p.validate()
        dims=FORMATS[p.format] or info[p.cuts[0].path][:2]
        if p.format=="Original" and p.cuts[0].rotation in (90,270):
            dims=dims[::-1]
        scale=min(1,768/max(dims))
        w,h=[max(4,round(x*scale/4)*4) for x in dims]
        self.start_pos=t
        part,self.skip=seek_project(p,t)
        if self.cancelled.is_set():
            return
        with tempfile.TemporaryDirectory() as folder:
            self._render(part,None,True,info,w,h,min(30,p.fps),folder)

    def stream(self,args,tmp,w,h,fps):
        args+=["-ss",str(self.skip),"-c:v","rawvideo","-pix_fmt","bgr24","-threads:v","2",
               "-r",str(fps),"-c:a","pcm_s16le","-ar","48000","-ac","2","-f","avi","pipe:1"]
        if self.cancelled.is_set():
            return
        with tempfile.TemporaryFile() as log, subprocess.Popen(args,cwd=tmp,stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=log,creationflags=FLAGS) as proc:
            self.process=proc
            audio=None
            try:
                if self.cancelled.is_set():
                    return
                if not self.mute:
                    audio=Audio()
                pending=deque()
                index=0
                epoch=None
                def present():
                    nonlocal epoch
                    stamp,buf=pending.popleft()
                    if epoch is None:
                        epoch=time.monotonic()
                    wait=epoch+stamp-time.monotonic()
                    if self.cancelled.wait(max(0,wait)):
                        return
                    if wait<-.16 and pending:
                        self.dropped+=1
                        return
                    if self.latency is None:
                        self.latency=time.monotonic()-self.started
                    img=Image.frombytes("RGB",(w,h),buf,"raw","BGR",0,1)
                    self.emit(self.start_pos+stamp,img)
                    self.shown+=1
                for pcm,data in chunks(proc.stdout):
                    if self.cancelled.is_set():
                        return
                    if pcm:
                        if audio:
                            audio.feed(data)
                            while len(audio.buffers)>14 and not self.cancelled.wait(.005):
                                audio.free()
                        continue
                    if len(data)!=w*h*3:
                        raise ValueError("Dimensões de pré-visualização inválidas.")
                    pending.append((index/fps,data))
                    index+=1
                    if len(pending)>=3:
                        present()
                while pending and not self.cancelled.is_set():
                    present()
                if proc.wait()!=0:
                    log.seek(0)
                    raise RuntimeError(log.read(300).decode("utf8","replace"))
                if not index:
                    raise RuntimeError("Sem fotogramas para reproduzir.")
                if audio:
                    deadline=time.monotonic()+.5
                    while audio.buffers and time.monotonic()<deadline and not self.cancelled.wait(.005):
                        audio.free()
            finally:
                if proc.poll() is None:
                    proc.terminate()
                self.process=None
                if audio:
                    audio.close()

