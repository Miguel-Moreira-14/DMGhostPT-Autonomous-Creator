"""OBS projector presentation. No access to capture hardware or desktop pixels."""
import ctypes as C
from ctypes import wintypes as W
import time
from pathlib import Path

user=C.WinDLL("user32")
kernel=C.WinDLL("kernel32")
dwm=C.WinDLL("dwmapi")
callback=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
kernel.OpenProcess.restype=W.HANDLE
kernel.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
kernel.CloseHandle.argtypes=[W.HANDLE]


def projectors(source):
    found={}
    @callback
    def visit(h,_):
        pid=W.DWORD()
        user.GetWindowThreadProcessId(h,C.byref(pid))
        title=C.create_unicode_buffer(512)
        user.GetWindowTextW(h,title,512)
        if source not in title.value:
            return True
        handle=kernel.OpenProcess(0x1000,False,pid.value)
        if handle:
            try:
                path=C.create_unicode_buffer(1024)
                size=W.DWORD(1024)
                if kernel.QueryFullProcessImageNameW(handle,0,path,C.byref(size)) and Path(path.value).name.lower()=="obs64.exe":
                    found[h]=(title.value,user.IsWindowVisible(h))
            finally:
                kernel.CloseHandle(handle)
        return True
    user.EnumWindows(visit,0)
    return found


import io
import threading
from PIL import Image

MODES={"Automática · 60 FPS":60, "Equilibrada · 30 FPS":30,
       "Económica · 15 FPS":15, "Desligada":0}


class Guard:
    """Cap preview only. Recheck OBS deltas every second, recover slowly."""
    def __init__(self):
        self.prev=None
        self.limit=60
        self.good=0
        self.reason=""

    def update(self,stats):
        previous=self.prev
        self.prev=stats.copy()
        if previous is None:
            return self.limit
        rendered=stats["renderTotalFrames"]-previous["renderTotalFrames"]
        missed=max(0,stats["renderSkippedFrames"]-previous["renderSkippedFrames"])
        output=max(0,stats["outputSkippedFrames"]-previous["outputSkippedFrames"])
        if rendered<0:
            self.good=0
            return self.limit
        target=min(60,stats.get("target",60))
        late=stats["averageFrameRenderTime"]>800/target
        if not rendered or output or missed>=max(2,rendered*.03):
            self.limit=0
            self.reason="Proteção · perda de fotogramas"
            self.good=0
        elif missed or late or stats["activeFps"]<target*.96 or stats["cpuUsage"]>80:
            self.limit={60:30,30:15,15:0,0:0}[self.limit]
            self.reason="Proteção · carga elevada"
            self.good=0
        else:
            self.good+=1
            if self.good>=30 and self.limit<60:
                self.limit={0:15,15:30,30:60}[self.limit]
                self.reason="" if self.limit==60 else "A recuperar"
                self.good=0
        return self.limit


class Props(C.Structure):
    _fields_=[("flags",W.DWORD),("dest",W.RECT),("src",W.RECT),
              ("opacity",W.BYTE),("visible",W.BOOL),("client",W.BOOL)]


def fit(x,y,w,h):
    width=min(w,h*16//9)
    height=width*9//16
    x+=(w-width)//2
    y+=(h-height)//2
    return W.RECT(x,y,x+width,y+height)


class Projector:
    def __init__(self):
        self.hwnd=None
        self.thumb=W.HANDLE()
        self.source=""
        self.bounds=None

    def open(self,obs,source,destination):
        before=set(projectors(source))
        obs.request("OpenSourceProjector",{"sourceName":source,"monitorIndex":-1})
        for i in range(40):
            time.sleep(.05)
            candidates=[h for h,(title,visible) in projectors(source).items()
                        if h not in before and title.endswith(source) and
                        any(term in title.lower() for term in ("projetor","projector"))]
            if len(candidates)==1:
                break
        if len(candidates)!=1:
            raise RuntimeError("Projetor do OBS não identificado")
        self.hwnd=candidates[0]
        self.source=source
        # Keep only our projector off the desktop, without capturing the monitor.
        h=self.hwnd
        user.SetWindowLongW(h,-20,(user.GetWindowLongW(h,-20)|0x08000080)&~0x40000)
        user.SetWindowLongW(h,-16,user.GetWindowLongW(h,-16)&~0x00cf0000)
        left=user.GetSystemMetrics(76)-2100
        user.SetWindowPos(h,1,left,0,1920,1080,0x10|0x20|0x40)
        user.ShowWindowAsync(h,4)
        hr=dwm.DwmRegisterThumbnail(destination,h,C.byref(self.thumb))
        if hr:
            self.close()
            raise OSError("Pré-visualização Windows indisponível")

    def resize(self,rect):
        if rect==self.bounds:
            return
        props=Props()
        props.flags=1|8|16
        props.dest=fit(*rect)
        props.visible=True
        props.client=True
        if dwm.DwmUpdateThumbnailProperties(self.thumb,C.byref(props)):
            raise OSError("Falha ao apresentar o projetor")
        self.bounds=rect

    def close(self):
        if self.thumb.value:
            dwm.DwmUnregisterThumbnail(self.thumb)
            self.thumb=W.HANDLE()
        if self.hwnd and self.hwnd in projectors(self.source):
            user.PostMessageW(self.hwnd,0x10,0,0)
        self.hwnd=None
        self.bounds=None


class Preview:
    """Dedicated socket, no Tk calls outside the UI thread, no frame backlog."""
    def __init__(self,home,stop):
        self.home=home
        self.stop=stop
        self.target=None
        self.source=""
        self.url=""
        self.mode=60
        self.rate=0
        self.frame=None
        self.status=""
        self.guard=Guard()
        self.stats={}
        self.streaming=False
        self.recording=False
        self.ready=False
        self.native=Projector()

    def run(self):
        from studio_capture import saved_password,ObsWebSocket
        obs=None
        last=next_frame=0
        url=""
        current=None
        video_fps=60
        try:
            while not self.stop.is_set():
                try:
                    if not self.url:
                        self.stop.wait(.3)
                        continue
                    if url!=self.url or obs is None:
                        if obs:
                            obs.close()
                        url=self.url
                        obs=ObsWebSocket(url,saved_password(self.home/"data/obs.dpapi"),timeout=2)
                        obs.connect()
                        settings=obs.request("GetVideoSettings")
                        video_fps=settings["fpsNumerator"]/settings["fpsDenominator"]
                        self.guard=Guard()
                        last=0
                    now=time.monotonic()
                    if now-last>=1:
                        stats=obs.request("GetStats")
                        stats["target"]=video_fps
                        self.stats=stats
                        self.streaming=obs.request("GetStreamStatus")["outputActive"]
                        self.recording=obs.request("GetRecordStatus")["outputActive"]
                        self.guard.update(stats)
                        last=now
                    target=self.target
                    source=self.source
                    rate=min(self.mode,self.guard.limit) if target and self.ready and source else 0
                    key=(rate,source,target[0] if target else None)
                    if current!=key:
                        self.native.close()
                        self.frame=None
                        current=key
                    self.rate=rate
                    self.status=self.guard.reason
                    if rate==60:
                        if not self.native.hwnd:
                            self.native.open(obs,source,target[0])
                        if not user.IsWindow(self.native.hwnd):
                            raise RuntimeError("Projetor fechado")
                        self.native.resize(target[1])
                        self.status=f"OBS · {min(video_fps,self.stats['activeFps']):.0f} FPS"
                    elif rate and now>=next_frame:
                        next_frame=max(now+0.001,next_frame+1/rate) if next_frame>now-1/rate else now+1/rate
                        raw=obs.request("GetSourceScreenshot",dict(sourceName=source,imageFormat="jpg",
                            imageWidth=640,imageHeight=360,imageCompressionQuality=78))["imageData"]
                        import base64
                        im=Image.open(io.BytesIO(base64.b64decode(raw.split(",")[-1])))
                        im.load()
                        self.frame=im
                    self.stop.wait(max(.002,min(.08,next_frame-time.monotonic())) if rate in (15,30) else .08)
                except Exception as exc:
                    self.native.close()
                    self.rate=0
                    self.frame=None
                    self.status="Pré-visualização pausada · "+str(exc)[:65]
                    if obs:
                        obs.close()
                    obs=None
                    self.stop.wait(3)
        finally:
            self.native.close()
            if obs:
                obs.close()


def show_preview(a):
    """Report the Tk client area to the native compositor in device pixels."""
    from PIL import ImageTk
    player=a.player
    screen=a.screen
    if a.stop.is_set() or a.page!="Dashboard":
        player.target=None
        return
    if screen.winfo_ismapped() and a.state() not in ("iconic","withdrawn"):
        hwnd=screen.winfo_id()
        parent=user.GetAncestor(hwnd,2)
        rect=W.RECT()
        user.GetClientRect(hwnd,C.byref(rect))
        pt=W.POINT()
        user.MapWindowPoints(hwnd,parent,C.byref(pt),1)
        player.target=(parent,(pt.x,pt.y,rect.right,rect.bottom))
    else:
        player.target=None
    frame=player.frame
    if player.rate in (15,30) and frame is not None and frame is not getattr(screen,"last_frame",None):
        screen.last_frame=frame
        w,h=screen.winfo_width(),screen.winfo_height()
        size=fit(0,0,w,h)
        if min(size.right-size.left,size.bottom-size.top)>0:
            screen.photo=ImageTk.PhotoImage(frame.resize((size.right-size.left,size.bottom-size.top),Image.Resampling.BILINEAR))
            screen.delete("all")
            screen.create_image(w//2,h//2,image=screen.photo)
    screen.after(12 if player.rate in (15,30) else 100,lambda:show_preview(a))

