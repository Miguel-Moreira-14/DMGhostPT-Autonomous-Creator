"""Timeline interactions, selection and local media analysis for the Clipper."""
from pathlib import Path
import copy
import math
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog
from PIL import Image,ImageTk
import clip_effects as fx
from editor_widgets import Rail
import clip_layers as layers
from clip_render import FLAGS, AUDIO, VIDEO, probe

CYAN="#41dec8"
DARK="#090d15"
WHITE="#f3f6fc"
INK="#9eaec8"


def clock(t):
    return f"{int(t//60):02}:{t%60:05.2f}"


class Timeline:
    def timeline_setup(self,bottom,row,button,label):
        self.layer_index=None
        self.zoom_factor=1
        self.magnet=True
        self.drag=None
        self.track_cache={}
        self.track_pending=set()
        self.workers=[]
        self.analysis_gate=threading.Semaphore(2)
        self.lanes=[]
        bar=row(bottom)
        self.time_label=label(bar,"00:00",CYAN)
        for name,action in (("Dividir",self.split_selected),("Duplicar",self.copy_selected),
                            ("Remover",self.delete_selected),("←",lambda:self.order(-1)),
                            ("→",lambda:self.order(1)),("−",lambda:self.zoom_by(.5)),
                            ("+",lambda:self.zoom_by(2)),("Ajustar",lambda:self.zoom_by(0))):
            button(bar,name,action)
        self.snap_btn=button(bar,"Íman ✓",self.toggle_magnet)
        button(bar,"Cancelar processo",self.cancel,side="right")
        self.timeline=tk.Canvas(bottom,height=174,bg=DARK,highlightthickness=0,cursor="crosshair")
        vertical=Rail(bottom,command=self.timeline.yview)
        horizontal=Rail(bottom,orient="horizontal",command=self.timeline.xview)
        horizontal.pack(side="bottom",fill="x")
        vertical.pack(side="right",fill="y")
        self.timeline.configure(xscrollcommand=horizontal.set,yscrollcommand=vertical.set)
        self.timeline.pack(fill="x",expand=True)
        for event,method in [("<Button-1>",self.press),("<B1-Motion>",self.dragging),
                             ("<ButtonRelease-1>",self.release_drag),("<MouseWheel>",self.wheel)]:
            self.timeline.bind(event,method)
        self.timeline.bind("<Configure>",lambda e:self.draw())
        self.bind("<KeyPress>",self.hotkey)

    def toggle_magnet(self):
        self.magnet=not self.magnet
        self.snap_btn.configure(text="Íman ✓" if self.magnet else "Íman ×")

    @property
    def layer(self):
        if self.layer_index is not None and 0<=self.layer_index<len(self.project.layers):
            return self.project.layers[self.layer_index]
        return None

    def add_layer(self,kind):
        if not self.cut:
            return self.note("Começa por adicionar um vídeo à pista principal.")
        if not self.apply():
            return
        path=""
        duration=4
        try:
            if kind!="Texto":
                exts={"Imagem":layers.IMAGES,"Vídeo":VIDEO,"Áudio":AUDIO+VIDEO}[kind]
                path=filedialog.askopenfilename(parent=self,title="Adicionar camada de "+kind,
                                                filetypes=[(kind," ".join("*"+s for s in exts))])
                if not path:
                    return
                if kind=="Áudio":
                    duration=layers.audio_duration(path)
                elif kind=="Vídeo":
                    duration=probe(path)[2]
            start=min(max(0,self.length()-.1),self.position)
            obj=layers.Layer(kind,round(start,4),max(.05,round(min(self.length()-start,duration),4)),
                             path=path,text="Título" if kind=="Texto" else "",
                             width=52 if kind=="Texto" else 36,volume=0 if kind=="Vídeo" else 100)
            obj.validate()
        except Exception as exc:
            return self.note(exc)
        self.record()
        self.inspector.yview_moveto(0)
        self.layer_index=len(self.project.layers)
        self.project.layers.append(obj)
        self.refresh()
        self.timeline.yview_moveto(0)
        self.note("Camada adicionada • arrasta para mover, usa as margens para cortar. O fim da pista principal limita a exportação.")

    def position_layer(self,event):
        if not self.layer:
            if event.type==tk.EventType.ButtonPress:
                self.select_target(event)
            return
        if self.job or self.player or self.layer.kind=="Áudio" or not hasattr(self,"photo"):
            return
        for key,p,width,size in (("x",event.x,self.screen.winfo_width(),self.photo.width()),
                                 ("y",event.y,self.screen.winfo_height(),self.photo.height())):
            self.fields[key].set(str(round(max(0,min(100,100*(p-(width-size)/2)/size)),2)))
        self.positioning=True
        self.note(f"Centro da camada   •   X {self.fields['x'].get()}%   Y {self.fields['y'].get()}%")

    def finish_position(self,event):
        if getattr(self,"positioning",False):
            self.positioning=False
            if self.layer:
                self.apply()

    def layer_form(self,row,button,label):
        layer=self.layer
        label(row(self.panel),f"CAMADA {self.layer_index+1}   /   {layer.kind.upper()}",CYAN)
        if layer.kind=="Texto":
            self.field("text","Título",layer.text)
            self.field("font","Letra",layer.font,layers.FONTS)
            self.field("tint","Cor",layer.tint,layers.TINTS)
        else:
            label(row(self.panel),layer.title[:38],WHITE)
        self.field("start","Início na montagem (s)",layer.start)
        self.field("duration","Duração (s)",layer.duration)
        if layer.kind in ("Vídeo","Áudio"):
            self.field("offset","Entrada na origem (s)",layer.offset)
            self.field("volume","Som (%)",layer.volume)
        if layer.kind=="Vídeo":
            button(row(self.panel),"Desligar recorte IA" if layer.cutout else "Recortar pessoa com IA",
                   lambda:self.portrait(None),"#b31d3d")
        if layer.kind!="Áudio":
            self.field("animation","Animação",layer.animation,layers.ANIMATIONS)
            self.field("entrance","Tempo (s)",layer.entrance)
            self.field("x","Centro X (%)",layer.x)
            self.field("y","Centro Y (%)",layer.y)
            self.field("width","Largura (%)",layer.width)
            self.field("opacity","Opacidade (%)",layer.opacity)
        self.field("fade","Fade (s)",layer.fade)
        self.field("enabled","Ativa","Sim" if layer.enabled else "Não",["Sim","Não"])
        line=row(self.panel,pady=4)

        button(line,"Pista principal",lambda:self.change_tab("CORTE"))
        self.last_form=self.snapshot()
        for tab in self.tabs.values():
            tab.configure(bg="#202c40")

    def change_layer(self):
        p=copy.deepcopy(self.project)
        obj=p.layers[self.layer_index]
        try:
            for field,value in self.snapshot()[0].items():
                if field=="enabled":
                    value=value=="Sim"
                elif field not in ("text","font","tint","animation"):
                    value=float(value.replace(",","."))
                setattr(obj,field,value)
            obj.validate()
            if obj.start>=self.length():
                raise ValueError("A camada começa depois do fim do vídeo.")
            if obj.kind in ("Áudio","Vídeo"):
                duration=layers.audio_duration(obj.path) if obj.kind=="Áudio" else probe(obj.path)[2]
                if obj.offset+obj.duration>duration+.02:
                    raise ValueError("A camada excede a duração da origem.")
        except Exception as exc:
            self.note(exc)
            return False
        if obj.cutout and self.needs_mask(obj,obj.offset,obj.offset+obj.duration):
            self.analyse_person(p)
            return False
        self.record()
        self.project=p
        if not obj.start<=self.position<obj.start+obj.duration:
            self.locate(obj.start)
        self.refresh()
        self.note("Camada atualizada.")
        return True

    def edit_selected(self,action,delta=0):
        if not self.layer or not self.apply():
            return
        obj=self.layer
        i=self.layer_index
        stack=self.project.layers
        if action=="split" and not obj.start+.05<=self.position<=obj.start+obj.duration-.05:
            return self.note("Escolhe um instante dentro da camada.")
        if action=="order" and not 0<=i+delta<len(stack):
            return
        self.record()
        if action=="delete":
            stack.pop(i)
            self.layer_index=None
        elif action=="order":
            stack.insert(i+delta,stack.pop(i))
            self.layer_index+=delta
        else:
            other=copy.deepcopy(obj)
            if action=="split":
                d=self.position-obj.start
                other.start=self.position
                other.duration-=d
                if other.kind in ("Vídeo","Áudio"):
                    other.offset+=d
                obj.duration=d
            stack.insert(i+1,other)
            self.layer_index+=1
        self.refresh()

    def split_selected(self):
        self.edit_selected("split") if self.layer else self.split()

    def delete_selected(self):
        self.edit_selected("delete") if self.layer else self.remove()

    def copy_selected(self):
        self.edit_selected("duplicate") if self.layer else self.duplicate()

    def order(self,d):
        self.edit_selected("order",d) if self.layer else self.move(d)

    def hotkey(self,e):
        if isinstance(e.widget,(tk.Entry,tk.Text,tk.Spinbox)) or e.widget.winfo_toplevel()!=self:
            return
        k=e.keysym.lower()
        if e.state&4:
            actions={"n":self.new_project,"i":self.import_files,"e":self.export,"o":self.open_project,
                     "z":lambda:self.undo(bool(e.state&1)),"y":lambda:self.undo(True),
                     "b":self.split_selected,"d":self.copy_selected,"t":lambda:self.add_layer("Texto"),
                     "plus":lambda:self.zoom_by(2),"equal":lambda:self.zoom_by(2),"minus":lambda:self.zoom_by(.5)}
        else:
            step=(5 if e.state&1 else 1)/self.project.fps
            actions={"space":lambda:self.stop() if self.player else self.play(),"delete":self.delete_selected,
                     "left":lambda:self.step(-step),"right":lambda:self.step(step),
                     "home":lambda:self.go(0),"end":lambda:self.go(self.length()),"n":self.toggle_magnet}
        if k in actions:
            actions[k]()
            return "break"

    def zoom_by(self,amount):
        self.zoom_factor=min(64,max(1,self.zoom_factor*amount))
        self.draw()
        if self.cut:
            self.timeline.xview_moveto(max(0,self.position/self.length()-.5/self.zoom_factor))

    def wheel(self,e):
        if e.state&4:
            self.zoom_by(2 if e.delta>0 else .5)
        elif e.state&1:
            self.timeline.xview_scroll(-int(e.delta/120),"units")
        else:
            self.timeline.yview_scroll(-int(e.delta/120),"units")
        return "break"

    def analyse_track(self,c):
        token=(c.path,c.track)
        if token in self.track_cache or token in self.track_pending:
            return
        self.track_pending.add(token)
        def run():
            with self.analysis_gate:
                if self.closed:
                    return
                image=None
                peaks=[]
                length=c.end
                try:
                    cmd=["ffmpeg","-v","error","-nostdin","-threads","1","-protocol_whitelist","file,pipe","-i",c.path]
                    length=probe(c.path)[2]
                    buf=subprocess.check_output(cmd+["-frames:v","1","-vf","scale=62:35:force_original_aspect_ratio=decrease,pad=62:35:(ow-iw)/2:(oh-ih)/2",
                        "-pix_fmt","rgb24","-f","rawvideo","-"],stderr=subprocess.DEVNULL,timeout=8,creationflags=FLAGS)
                    image=Image.frombytes("RGB",(62,35),buf)
                    if length<1200:
                        pcm=subprocess.check_output(cmd+["-map",f"0:a:{c.track-1}","-ac","1","-ar","4000","-f","u8","-"],
                            stderr=subprocess.DEVNULL,timeout=15,creationflags=FLAGS)
                        step=max(1,len(pcm)//1600)
                        peaks=[max(abs(128-min(pcm[i:i+step])),abs(max(pcm[i:i+step])-128))
                               for i in range(0,len(pcm),step)]
                except Exception:
                    pass
                self.send(("track",token,(image,peaks,length)))
        worker=threading.Thread(target=run,daemon=True)
        self.workers=[w for w in self.workers if w.is_alive()]+[worker]
        worker.start()

    def draw(self):
        t=self.timeline
        t.delete("all")
        total=self.length()
        self.lanes=[]
        self.time_label.configure(text=f"{clock(self.position)}  /  {clock(total)}")
        if not total:
            t.configure(height=158)
            t.create_text(24,60,text="Importa um vídeo para começar a montagem",anchor="w",fill=INK,font=("Segoe UI",11))
            t.configure(scrollregion=(0,0,t.winfo_width(),t.winfo_height()))
            return
        left=90
        width=max(10,t.winfo_width()-left-8)*self.zoom_factor
        u=self.unit=width/total
        count=len(self.project.layers)
        need=min(max(156,self.winfo_height()-570),max(158,min(295,134+32*count+(27 if self.project.music else 0))))
        if int(t.cget("height"))!=need:
            t.configure(height=need)
        y=25+count*32
        self.base_y=y
        height=y+104+(27 if self.project.music else 0)
        t.configure(scrollregion=(0,0,width+left+8,max(t.winfo_height(),height)))
        tick=next((v for v in (.04,.1,.25,.5,1,2,5,10,15,30,60,120,300,600,1200,3600) if v*u>77),3600)
        for i in range(int(total/tick)+1):
            x=left+i*tick*u
            t.create_line(x,19,x,height,fill="#182231")
            t.create_text(x,10,text=clock(i*tick),fill=INK,anchor="w",font=("Segoe UI",8))
        def lane(at,h,name):
            t.create_rectangle(left,at,left+width,at+h,outline="",fill="#111924")
            t.create_text(7,at+h/2,text=name,anchor="w",fill=INK,font=("Segoe UI",8,"bold"))
        def block(at,h,start,d,label,color,active):
            a=left+start*u
            b=a+d*u
            t.create_rectangle(a,at,b,at+h,fill=color,outline=CYAN if active else DARK,width=2)
            if b-a>35:
                t.create_text(a+8,at+h/2,text=label[:max(1,int((b-a-14)/8))],anchor="w",fill=WHITE,font=("Segoe UI",8,"bold"))
            return a,b
        for i,obj in enumerate(self.project.layers):
            top=y-32*(i+1)
            lane(top,29,f"{i+1}  {obj.kind}")
            col={"Vídeo":"#334f8c","Imagem":"#65408b","Áudio":"#115751","Texto":"#845a24"}[obj.kind]
            a,b=block(top,29,obj.start,min(obj.duration,max(0,total-obj.start)),obj.title,col if obj.enabled else "#28303b",i==self.layer_index)
            self.lanes.append((a,b,top,top+29,i))
        lane(y,52,"V1   Vídeo")
        lane(y+54,22,"A1   Som")
        lane(y+78,23,"CC   Legendas")
        if self.project.music:
            lane(y+103,24,"A2   Música")
            block(y+103,24,0,total,Path(self.project.music).name,"#1d5354",False)
        for i,(start,c) in enumerate(zip(fx.starts(self.project.cuts),self.project.cuts)):
            self.analyse_track(c)
            active=i==self.index and self.layer is None
            a,b=block(y,52,start,c.duration,"","#2b4260" if not active else "#384f75",active)
            self.lanes.append((a,b,y,y+76,~i))
            image,peaks,dur=self.track_cache.get((c.path,c.track),(None,[],1))
            shift=8
            if image and b-a>78:
                t.create_image(a+5,y+7,image=image,anchor="nw")
                shift=73
            if b-a>shift+14:
                t.create_text(a+shift,y+20,text=Path(c.path).name[:int((b-a-shift)/8)],anchor="w",fill=WHITE,font=("Segoe UI",9,"bold"))
                if b-a>shift+75:
                    t.create_text(a+shift,y+36,text=f"{c.duration:.2f} s   ×{c.speed:g}",anchor="w",fill=INK,font=("Segoe UI",8))
            t.create_rectangle(a,y+54,b,y+76,fill="#124040" if c.volume else "#272b33",outline=DARK)
            if peaks and c.volume:
                points=[]
                for x in range(int(a)+1,int(b),max(2,int(width/900))):
                    idx=min(len(peaks)-1,max(0,int((c.start+(x-a)/u*c.speed)*len(peaks)/dur)))
                    amp=min(10,math.sqrt(peaks[idx])*c.volume/100)
                    points.extend((x,y+65-amp,x,y+65+amp))
                if len(points)>=4:
                    t.create_line(*points,fill="#49bba9")
            for kt,*_ in c.keys:
                if c.start<=kt<c.end:
                    x=a+(kt-c.start)*u/c.speed
                    t.create_polygon(x-3,y+47,x,y+43,x+3,y+47,x,y+51,fill=CYAN)
            if fx.overlap(self.project.cuts,i):
                t.create_rectangle(b-fx.overlap(self.project.cuts,i)*u,y-3,b,y+2,fill="#ffc560",outline="")
        for a,b,text in self.project.lines():
            block(y+78,23,a,b-a,text,"#755127",False)
        self.playhead()

    def playhead(self):
        if not self.cut:
            return
        t=self.timeline
        t.delete("playhead")
        left=90
        width=self.unit*self.length()
        height=self.base_y+104+(27 if self.project.music else 0)
        x=left+self.position*self.unit
        self.time_label.configure(text=f"{clock(self.position)}  /  {clock(self.length())}")
        t.create_line(x,0,x,height,fill=WHITE,width=2,tags="playhead")
        t.create_polygon(x-6,0,x+6,0,x,8,fill=WHITE,tags="playhead")
        if self.player and not t.canvasx(0)<=x<t.canvasx(t.winfo_width()):
            t.xview_moveto(max(0,(x-100)/(width+left+8)))

    def press(self,e):
        self.drag=None
        if not self.cut or not self.apply():
            return
        self.stop()
        t=self.timeline
        t.focus_set()
        x,y=t.canvasx(e.x),t.canvasy(e.y)
        if x<90:
            if self.base_y+78<=y<self.base_y+101:
                self.change_tab("LEGENDAS")
            elif y>=self.base_y+103:
                self.change_tab("SAÍDA")
            return
        pos=max(0,min(self.length()-.001,(x-90)/self.unit))
        for a,b,lo,hi,i in reversed(self.lanes):
            if a<=x<=b and lo<=y<=hi:
                self.layer_index=i if i>=0 else None
                if i<0:
                    self.index=~i
                    if self.tab in ("MOVIMENTO","MÁSCARA","FUNDO"):
                        self.invalidate()
                edge="left" if x-a<6 else "right" if b-x<6 else "move"
                self.drag=(i,x,edge,a,b)
                self.position=pos
                if i>=0:
                    self.locate(pos)
                self.inspector.yview_moveto(0)
                self.refresh()
                return
        self.layer_index=None
        self.form()
        self.go(pos)
        if y>=self.base_y+78 and y<self.base_y+101:
            self.change_tab("LEGENDAS")

    def dragging(self,e):
        if not self.cut or self.job:
            return
        x=self.timeline.canvasx(e.x)
        if not self.drag:
            self.go((x-90)/self.unit)
            return
        self.timeline.delete("guide")
        self.timeline.create_line(x,0,x,self.base_y+100,fill=CYAN,width=2,tags="guide")

    def release_drag(self,e):
        if not self.drag:
            return
        i,x,edge,a,b=self.drag
        self.drag=None
        self.timeline.delete("guide")
        target=self.timeline.canvasx(e.x)
        if abs(target-x)<4 or self.job:
            return
        delta=(target-x)/self.unit
        if self.magnet:
            point=((b if edge=="right" else a)-90)/self.unit+delta
            nearest=min([*fx.starts(self.project.cuts),self.length()],key=lambda v:abs(v-point))
            if abs(nearest-point)*self.unit<=8:
                delta+=nearest-point
        p=copy.deepcopy(self.project)
        try:
            if i>=0:
                obj=p.layers[i]
                if edge=="move":
                    obj.start=max(0,min(self.length()-.05,obj.start+delta))
                elif edge=="left":
                    obj.start+=delta
                    obj.duration-=delta
                    if obj.kind in ("Vídeo","Áudio"):
                        obj.offset+=delta
                else:
                    obj.duration+=delta
                if obj.kind in ("Vídeo","Áudio") and edge!="move":
                    limit=layers.audio_duration(obj.path) if obj.kind=="Áudio" else probe(obj.path)[2]
                    if obj.offset+obj.duration>limit+.02:
                        raise ValueError("A camada ultrapassa a origem.")
                pos=obj.start
            else:
                c=p.cuts[~i]
                if edge=="move":
                    dest=sum(90+t*self.unit<=target for t in fx.starts(p.cuts))-1
                    dest=max(0,min(len(p.cuts)-1,dest))
                    if dest==~i:
                        return
                    p.cuts.insert(dest,p.cuts.pop(~i))
                elif edge=="left":
                    c.start+=delta*c.speed
                else:
                    c.end+=delta*c.speed
                pos=list(fx.starts(p.cuts))[dest if edge=="move" else ~i]
            p.validate()
        except Exception as exc:
            return self.note(exc)
        obj=p.layers[i] if i>=0 else c
        if i>=0 and obj.cutout and self.needs_mask(obj,obj.offset,obj.offset+obj.duration):
            return self.analyse_person(p)
        if i<0 and obj.key.startswith("IA ") and self.needs_mask(obj,obj.start,obj.end):
            return self.analyse_person(p)
        self.record()
        self.project=p
        self.locate(pos)
        self.refresh()

