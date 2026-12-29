"""DMGhostPT native montage window. Rendering never blocks the Observer."""
import copy
from io import BytesIO
from pathlib import Path
import os
import queue
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from clip_player import Player
from clip_tools import Tools
from clip_highlights import Highlights
import portrait_mask as ai

from PIL import Image, ImageTk
from clip_render import Project, Cut, Job, FORMATS, COLORS, LOOKS, VIDEO, AUDIO, FLAGS, probe, media

BG="#090d15"
PANEL="#101723"
FIELD="#202c40"
WHITE="#edf2fc"
DIM="#a0afc6"
RED="#b31d3d"
MINT="#44e1bb"
FONT=("Segoe UI",9)


def clock(t):
    return f"{int(t//60):02}:{t%60:05.2f}"


def row(parent,**options):
    f=tk.Frame(parent,bg=parent["bg"])
    f.pack(fill="x",**options)
    return f


def label(parent,text,color=DIM,side="left"):
    w=tk.Label(parent,text=text,bg=parent["bg"],fg=color,font=FONT,anchor="w")
    w.pack(side=side,padx=4,pady=3)
    return w


def button(parent,text,action,color=FIELD,side="left"):
    w=tk.Button(parent,text=text,command=action,bg=color,fg=WHITE,relief="flat",bd=0,
                activebackground="#513045",activeforeground=WHITE,cursor="hand2",
                font=("Segoe UI",9,"bold"),padx=9,pady=6)
    w.pack(side=side,padx=2,pady=2)
    return w


def number(x):
    return float(x.strip().replace(",","."))


import clip_effects as fx
from motion_controls import Motion


from clip_timeline import Timeline
from editor_widgets import Rail, MediaBin
import clip_layers as layers


class Editor(Highlights,Tools,Timeline,Motion,tk.Toplevel):
    def __init__(self,parent,clips=(),initial=None):
        super().__init__(parent)
        self.title("DMGhostPT Clipper   •   Editor de vídeo")
        self.configure(bg=BG)
        self.geometry(f"{min(1480,self.winfo_screenwidth()-40)}x{min(890,self.winfo_screenheight()-90)}+16+16")
        self.minsize(1050,680)
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.project=Project()
        self.index=0
        self.position=0.
        self.saved=self.project.dumps()
        self.history=[]
        self.future=[]
        self.project_path=None
        self.temp=tempfile.TemporaryDirectory(prefix="DMGhostPT-")
        self.preview=None
        self.frame_job=None
        self.serial=0
        self.player=None
        self.job=None
        self.events=queue.Queue(maxsize=6)
        self.pending=None
        self.closed=False
        self.fields={}
        self.captions=None
        self.tab="CORTE"
        self.last_form=None
        bar=row(self,padx=9,pady=7)
        label(bar,"DMGHOSTPT   /   EDITOR",MINT)
        button(bar,"Novo",self.new_project)
        button(bar,"+ Importar",self.import_files,RED)
        button(bar,"Abrir projeto",self.open_project)
        button(bar,"Guardar",self.save)
        button(bar,"Desfazer",lambda:self.undo(False))
        button(bar,"Refazer",lambda:self.undo(True))
        button(bar,"EXPORTAR MP4",self.export,RED,"right")
        if hasattr(parent,"enqueue_edit"):
            button(bar,"Enviar para fila",self.enqueue_edit,RED,"right")
        button(bar,"SRT",self.export_srt,FIELD,"right")
        self.status=tk.Label(self,bg=PANEL,fg=MINT,anchor="w",padx=12,pady=6,font=FONT)
        self.status.pack(side="bottom",fill="x")
        bottom=tk.Frame(self,bg=PANEL,padx=8,pady=6)
        bottom.pack(side="bottom",fill="x",padx=10,pady=5)
        self.timeline_setup(bottom,row,button,label)
        tools=row(self,padx=10,pady=(0,5))
        label(tools,"CAMADAS",DIM)
        for kind in ("Vídeo","Imagem","Texto","Áudio"):
            button(tools,"+ "+kind,lambda k=kind:self.add_layer(k))
        label(tools,"  |  ")
        for text,tab in (("Recorte IA","FUNDO"),("Legendas IA","LEGENDAS"),("Efeitos","IMAGEM"),("Transições","TRANSIÇÃO"),("Formato","SAÍDA")):
            button(tools,text,lambda t=tab:self.change_tab(t))
        if hasattr(parent,"lib"):
            button(tools,"Momentos",self.montage_moments)
        button(tools,"Atalhos",self.shortcuts,side="right")
        main=tk.Frame(self,bg=BG)
        main.pack(fill="both",expand=True,padx=10)
        right=tk.Frame(main,bg=PANEL,width=360,padx=7,pady=6)
        right.pack(side="right",fill="y")
        right.pack_propagate(False)
        tabs=row(right)
        self.tabs={}
        for name in ("CORTE","IMAGEM","LEGENDAS","SAÍDA"):
            self.tabs[name]=button(tabs,name,lambda t=name:self.change_tab(t))
            self.tabs[name].configure(padx=5)
        more=row(right)
        for name in ("MOVIMENTO","MÁSCARA","FUNDO","TRANSIÇÃO"):
            self.tabs[name]=button(more,name,lambda t=name:self.change_tab(t))
            self.tabs[name].configure(padx=3,font=("Segoe UI",8,"bold"))
        self.apply_btn=button(row(right,side="bottom",pady=(4,0)),"Aplicar alterações",self.apply,RED)
        self.apply_btn.pack_configure(fill="x",expand=True)
        holder=tk.Canvas(right,bg=PANEL,highlightthickness=0)
        scroll=Rail(right,command=holder.yview)
        scroll.pack(side="right",fill="y")
        holder.configure(yscrollcommand=scroll.set)
        holder.pack(fill="both",expand=True)
        self.inspector=holder
        self.panel=tk.Frame(holder,bg=PANEL)
        item=holder.create_window(0,0,anchor="nw",window=self.panel)
        holder.bind("<Configure>",lambda e:holder.itemconfigure(item,width=e.width))
        self.panel.bind("<Configure>",lambda e:holder.configure(scrollregion=holder.bbox("all")))
        left=tk.Frame(main,bg=PANEL,width=200,padx=6,pady=5)
        left.pack(side="left",fill="y")
        left.pack_propagate(False)
        self.prompter=None
        btn_studio=button(row(left),"●  TELEPONTO E CÂMARA",self.open_prompter,RED)
        btn_studio.pack_configure(fill="x",expand=True)
        for text,action in (("Montagem IA",self.highlights_ai),("Aprender edição",self.learn_edit)):
            button(row(left),text,action).pack_configure(fill="x",expand=True)
        label(row(left),"BIBLIOTECA",WHITE)
        self.library=MediaBin(left)
        self.library.pack(fill="both",expand=True,pady=5)
        self.tracks={}
        self.paths=[]
        for path in clips:
            if Path(path).is_file():
                self.add_library(str(path))
        self.library.bind("<Double-Button-1>",lambda e:self.from_library())
        button(row(left),"+ Adicionar à montagem",self.from_library)
        label(row(left),"SEQUÊNCIA",WHITE)
        self.sequence=tk.Listbox(left,bg=BG,fg=WHITE,bd=0,highlightthickness=0,
                                 height=3,selectbackground=RED,exportselection=False,font=FONT)
        self.sequence.pack(fill="both",expand=True)
        self.sequence.bind("<<ListboxSelect>>",self.select)
        center=tk.Frame(main,bg=BG)
        center.pack(side="left",fill="both",expand=True,padx=8)
        controls=row(center,side="bottom",pady=6)
        button(controls,"▶ Ver montagem",self.play,RED)
        button(controls,"Ⅱ Pausa",self.stop)
        button(controls,"Início",lambda:self.go(0))
        self.muted=False
        self.audio_btn=button(controls,"Som ligado",self.toggle_audio)
        self.indicator=label(row(center),"MONITOR   /   ORIGINAL",DIM)
        self.screen=tk.Label(center,bg="#030508",fg=DIM,font=("Segoe UI",12),cursor="hand2",
                             text="Adiciona um vídeo para começar")
        self.screen.pack(fill="both",expand=True)
        self.screen.bind("<Button-1>",lambda e:self.position_layer(e) if self.cut else self.import_files())
        self.screen.bind("<B1-Motion>",self.position_layer)
        self.screen.bind("<ButtonRelease-1>",self.finish_position)
        self.bind("<Control-s>",lambda e:self.save())
        self.bind("<MouseWheel>",self.inspector_wheel)
        self.poll_id=self.after(15,self.poll)
        self.refresh()
        self.note("Importa um vídeo. Arrasta os clips para reordenar ou usa as margens para cortar. Ctrl + B divide no cursor.")
        if initial:
            self.after(90,lambda:self.add([initial]))

    def inspector_wheel(self,e):
        if str(e.widget).startswith(str(self.inspector)) and not isinstance(e.widget,tk.Text):
            self.inspector.yview_scroll(-int(e.delta/120),"units")
            return "break"

    def note(self,text):
        self.status.configure(text=str(text).replace("\n"," ")[:170])

    def add_library(self,path):
        if path not in self.paths:
            self.paths.append(path)
            self.library.add(path)

    def import_files(self):
        names=filedialog.askopenfilenames(parent=self,title="Importar vídeos",
            filetypes=[("Vídeos"," ".join("*"+s for s in VIDEO))])
        if names:
            self.add(names)

    def from_library(self):
        if self.library.curselection():
            self.add([self.paths[self.library.curselection()[0]]])

    def montage_moments(self):
        import json
        if not self.cut or not self.apply():
            return
        path=self.cut.path
        rows=self.master.lib.rows("""select q.payload from items q join items m on q.asset=m.id
            where q.type='CandidateQueue' and json_extract(m.payload,'$.path')=? order by q.rowid""",path)
        if not rows:
            self.note("Abre o projeto da montagem para consultar os momentos.")
            return
        choices=[json.loads(r[0])["candidate"] for r in rows]
        window=tk.Toplevel(self,bg=PANEL)
        window.title("Momentos · DMGhostPT")
        box=tk.Listbox(window,width=80,height=14,bg=BG,fg=WHITE,font=FONT,selectbackground=RED)
        box.pack(padx=12,pady=12)
        for choice in choices:
            used=any(c.path==path and c.start<choice["end"] and c.end>choice["start"] for c in self.project.cuts)
            box.insert("end",f'{"Na montagem" if used else "Disponível"}   {choice["start"]:.1f} – {choice["end"]:.1f} s   {choice["reason"]}')
        def insert():
            if not box.curselection() or not self.apply():
                return
            item=choices[box.curselection()[0]]
            if any(c.path==path and c.start<item["end"] and c.end>item["start"] for c in self.project.cuts):
                return messagebox.showinfo("Momentos","Este intervalo já está na montagem.",parent=window)
            self.record()
            cut=Cut(path,item["end"],item["start"],fade=.08,style="Realce")
            self.index=next((i for i,c in enumerate(self.project.cuts) if c.start>cut.start),len(self.project.cuts))
            self.project.cuts.insert(self.index,cut)
            self.layer_index=None
            self.refresh()
            window.destroy()
        button(window,"Adicionar à montagem",insert,RED)

    def add(self,paths):
        if not self.apply():
            return
        try:
            cuts=[]
            for path in paths:
                path=media(path,VIDEO)
                _,_,duration,self.tracks[path]=probe(path)
                cuts.append(Cut(path,duration))
        except Exception as exc:
            self.note(exc)
            return
        self.record()
        for c in cuts:
            self.add_library(c.path)
        self.layer_index=None
        self.index=len(self.project.cuts)
        self.project.cuts.extend(cuts)
        self.position=self.offset()
        self.refresh()

    def record(self):
        self.history=(self.history+[copy.deepcopy(self.project)])[-40:]
        self.future.clear()
        self.invalidate()

    def invalidate(self):
        self.stop()
        if self.preview:
            try:
                self.preview.unlink(missing_ok=True)
            except OSError:
                pass
        self.preview=None

    def undo(self,redo):
        if self.job:
            return
        a,b=(self.future,self.history) if redo else (self.history,self.future)
        if a:
            self.invalidate()
            b.append(self.project)
            self.layer_index=None
            self.project=a.pop()
            self.index=0
            self.position=0
            self.refresh()

    @property
    def cut(self):
        return self.project.cuts[self.index] if self.project.cuts else None

    def offset(self):
        return list(fx.starts(self.project.cuts))[self.index] if self.cut else 0

    def length(self):
        return list(fx.starts(self.project.cuts))[-1]+self.project.cuts[-1].duration if self.cut else 0

    def refresh(self):
        self.sequence.delete(0,"end")
        for i,c in enumerate(self.project.cuts):
            self.sequence.insert("end",f"{i+1:02}  {clock(c.duration)}  {Path(c.path).stem}")
        if self.cut:
            self.sequence.selection_set(self.index)
            self.sequence.see(self.index)
        else:
            self.screen.configure(image="",text="＋   Importar vídeo\n\nSeleciona um clip ou grava no teleponto.",font=("Segoe UI",11))
        self.form()
        self.draw()
        self.still()

    def change_tab(self,tab):
        if self.apply():
            self.stop()
            self.layer_index=None
            self.tab=tab
            self.inspector.yview_moveto(0)
            if tab in ("MOVIMENTO","MÁSCARA","FUNDO"):
                self.invalidate()
            self.form()
            self.still()

    def field(self,key,name,value,options=None):
        line=row(self.panel,pady=2)
        label(line,name)
        var=tk.StringVar(self,value=str(value))
        self.fields[key]=var
        if options:
            w=tk.OptionMenu(line,var,*options)
            w.configure(bg=FIELD,fg=WHITE,highlightthickness=0,relief="flat",width=20 if key=="track" else 13,font=FONT)
            w["menu"].configure(bg=FIELD,fg=WHITE)
        else:
            w=tk.Entry(line,textvariable=var,bg=FIELD,fg=WHITE,insertbackground=WHITE,
                       width=16,font=FONT,relief="flat")
        w.pack(side="right",ipady=3,padx=4)

    def form(self):
        for w in self.panel.winfo_children():
            w.destroy()
        self.fields={}
        self.captions=None
        self.apply_btn.configure(state="normal" if self.cut and not self.player and not self.job else "disabled")
        for key,b in self.tabs.items():
            b.configure(bg=RED if self.tab==key else FIELD)
        c=self.cut
        p=self.project
        if not c:
            label(row(self.panel),"Sem segmento selecionado")
            self.last_form=None
            return
        if self.layer:
            self.layer_form(row,button,label)
            return
        label(row(self.panel,pady=5),f"{self.index+1:02}   {Path(c.path).name[:34]}",WHITE)
        f=self.field
        if self.tab=="CORTE":
            f("start","Entrada (s)",c.start)
            f("end","Saída (s)",c.end)
            line=row(self.panel)
            for k,title in (("start","Marcar entrada"),("end","Marcar saída")):
                button(line,title,lambda key=k:self.fields[key].set(str(round(c.start+(self.position-self.offset())*c.speed,3))))
            f("speed","Velocidade  ·  0,5 – 2 ×",c.speed)
            f("interpolate","Interpolar ao exportar","Sim" if c.interpolate else "Não",["Sim","Não"])
            button(row(self.panel),"Rampa de velocidade",self.speed_curve)
            button(row(self.panel),"Detetar e rever pausas",lambda:self.cut_review(False))
            button(row(self.panel),"Reutilizar com outro vídeo",self.replace_source)
            if self.tracks.get(c.path,0)>1:
                if self.tracks[c.path]==3:
                    choices=["1 · Mistura + pistas","2 · Só microfone","3 · Só jogo"]
                    f("track","Áudio a exportar",choices[c.track-1],choices)
                else:
                    f("track","Pista • áudio e legendas",c.track,list(range(1,self.tracks[c.path]+1)))
            f("denoise","Reduzir ruído","Sim" if c.denoise else "Não",["Sim","Não"])
            f("volume","Som  ·  0 – 300 %",c.volume)
            f("fade","Fade de imagem e som (s)",c.fade)
        elif self.tab=="IMAGEM":
            f("effect","Efeito",c.effect,fx.EFFECTS)
            f("stabilize","Estabilizar imagem","Sim" if c.stabilize else "Não",["Sim","Não"])
            f("animation","Animação",c.animation,fx.MOVES)
            f("strength","Intensidade (%)",c.strength)
            f("easing","Curva dos keyframes",c.easing,fx.EASING)
            f("look","Filtro",c.look,LOOKS)
            f("fill","Enquadramento","Preencher" if c.fill else "Ajustar",["Ajustar","Preencher"])
            f("mirror","Espelhar","Sim" if c.mirror else "Não",["Sim","Não"])
            f("zoom","Zoom  ·  1 – 3 ×",c.zoom)
            f("brightness","Brilho  ·  −0,5 a 0,5",c.brightness)
            f("contrast","Contraste  ·  0,1 – 3",c.contrast)
            f("saturation","Saturação  ·  0 – 3",c.saturation)
            f("rotation","Rodar (graus)",c.rotation,[0,90,180,270])
        elif self.tab in ("MOVIMENTO","MÁSCARA","FUNDO","TRANSIÇÃO"):
            self.effects_form(c,row,label,button)
            if self.tab in ("MOVIMENTO","MÁSCARA") and c.keys:
                for key,value in zip(("cx","cy","zoom"),self.point()):
                    if key in self.fields:
                        self.fields[key].set(str(round(value,4)))
        elif self.tab=="LEGENDAS":
            f("style","Animação",c.style,fx.STYLES)
            speech=row(self.panel)
            button(speech,"Whisper • por palavra",lambda:self.speech(True),RED)
            button(speech,"Por frase",self.speech)
            label(row(self.panel),"Segundos no original  ·  início | fim | texto")
            self.captions=tk.Text(self.panel,bg=BG,fg=WHITE,insertbackground=WHITE,
                                  font=("Consolas",10),height=4,wrap="word",undo=True)
            self.captions.pack(fill="x",pady=3)
            self.captions.insert("1.0","\n".join(f"{a} | {b} | {text}" for a,b,text in c.captions))
            line=row(self.panel)
            button(line,"+ Texto no cursor",self.add_text)
            button(line,"Cortar por texto",lambda:self.cut_review(True))
            f("subtitle_font","Fonte",p.subtitle_font,("Arial","Segoe UI","Impact","Verdana"))
            f("subtitle_position","Posição",p.subtitle_position,("Automática","Alta","Média","Baixa"))
            f("subtitle_outline","Contorno · 0 a 8",p.subtitle_outline)
            f("color","Cor global",p.color,COLORS)
            f("size","Tamanho  ·  10 – 32",p.size)
        else:
            f("format","Tela",p.format,FORMATS)
            f("fps","Fotogramas/s",p.fps,[24,30,60])
            f("resolution","Resolução",p.resolution,layers.SIZES)
            f("quality","Qualidade",p.quality,layers.QUALITY)
            f("duck","Baixar música com som","Sim" if p.duck else "Não",["Sim","Não"])
            f("mix","Música  ·  0 – 100 %",p.mix)
            label(row(self.panel),Path(p.music).name[:38] if p.music else "Sem música adicional")
            line=row(self.panel)
            button(line,"+ Música",lambda:self.music(True))
            button(line,"Retirar música",lambda:self.music(False))
            label(row(self.panel),"MP4   /   H.264   /   AAC estéreo")

        self.last_form=self.snapshot()

    def snapshot(self):
        return ({k:v.get() for k,v in self.fields.items()},
                self.captions.get("1.0","end-1c") if self.captions else "")

    def portrait(self,mode):
        if self.job or self.player or not self.cut:
            return
        if not self.layer:
            self.fields["key"].set(mode)
            if self.snapshot()!=self.last_form:
                self.apply()
                return
        if not self.apply():
            return
        if self.layer and self.layer.cutout:
            self.record()
            self.layer.cutout=False
            self.refresh()
            return
        self.analyse_person(copy.deepcopy(self.project))

    def analyse_person(self,p):
        overlay=self.layer_index
        obj=p.layers[overlay] if overlay is not None else p.cuts[self.index]
        start=obj.offset if overlay is not None else obj.start
        end=start+obj.duration if overlay is not None else obj.end
        def done(mask):
            self.record()
            obj.ai_start=start
            obj.ai_end=end
            if overlay is not None:
                obj.cutout=True
            self.project=p
            self.refresh()
            self.note("Recorte IA aplicado • máscara local reutilizável. Revê os contornos no monitor.")
        self.work("A isolar a pessoa no dispositivo…",lambda job:ai.build(job,obj.path,start,end),done)

    def needs_mask(self,obj,start,end):
        return (obj.ai_start>start or obj.ai_end<end-.001 or
                not ai.filename(obj.path,obj.ai_start,obj.ai_end).is_file())

    def original_view(self):
        return not self.layer and (self.tab in ("MOVIMENTO","MÁSCARA") or
                    self.tab=="FUNDO" and self.cut and self.cut.key not in (ai.PERSON,ai.BLUR))

    def apply(self):
        if self.job:
            self.note("Aguarda ou cancela o processamento em curso.")
            return False
        if not self.cut or self.snapshot()==self.last_form:
            return True
        if self.layer:
            return self.change_layer()
        p=copy.deepcopy(self.project)
        c=p.cuts[self.index]
        try:
            for k,v in self.snapshot()[0].items():
                obj=p if hasattr(p,k) else c
                if k in ("fill","mirror","denoise","duck","interpolate","stabilize"):
                    val=v in ("Preencher","Sim")
                elif k=="track":
                    val=int(str(v).split()[0])
                elif k in ("fps","size","rotation"):
                    val=int(v)
                elif k in ("subtitle_font","subtitle_position","animation","effect","easing","look","format","color","style","mask","transition","key","keycolor","back","resolution","quality"):
                    val=v
                else:
                    val=number(v)
                setattr(obj,k,val)
            if self.captions:
                c.captions=[]
                for line in self.snapshot()[1].splitlines():
                    if line.strip():
                        a,b,text=line.split("|",2)
                        c.captions.append([number(a),number(b),text.strip()])
            p.validate()
        except Exception as exc:
            self.note(f"Verifica os campos • {exc}")
            return False
        if c.key in (ai.PERSON,ai.BLUR) and self.needs_mask(c,c.start,c.end):
            self.analyse_person(p)
            return False
        self.record()
        self.project=p
        self.position=max(self.offset(),min(self.position,self.offset()+c.duration-.01))
        self.refresh()
        self.note("Alterações aplicadas. Espaço para reproduzir ou pausar.")
        return True

    def add_text(self):
        a=round(self.cut.start+(self.position-self.offset())*self.cut.speed,3)
        self.captions.insert("end",("\n" if self.snapshot()[1].strip() else "")+f"{a} | {min(a+3,self.cut.end)} | Texto")
        self.captions.see("end")
        self.captions.focus_set()

    def music(self,add):
        if not self.apply():
            return
        path=filedialog.askopenfilename(parent=self,filetypes=[("Áudio"," ".join("*"+s for s in AUDIO))]) if add else ""
        if path or not add:
            self.record()
            self.project.music=path
            self.form()

    def split(self):
        if not self.apply() or not self.cut:
            return
        try:
            pair=self.cut.split(self.position-self.offset())
        except ValueError as exc:
            return self.note(exc)
        self.record()
        self.project.cuts[self.index:self.index+1]=pair
        self.index+=1
        self.position=self.offset()
        self.refresh()

    def duplicate(self):
        if self.apply() and self.cut:
            self.record()
            self.project.cuts.insert(self.index+1,copy.deepcopy(self.cut))
            self.index+=1
            self.position=self.offset()
            self.refresh()

    def move(self,delta):
        at=self.index+delta
        if self.apply() and 0<=at<len(self.project.cuts):
            self.record()
            self.project.cuts.insert(at,self.project.cuts.pop(self.index))
            self.index=at
            self.position=self.offset()
            self.refresh()

    def remove(self):
        if self.cut and not self.job:
            if len(self.project.cuts)==1 and self.project.layers:
                return self.note("Mantém um vídeo principal enquanto houver camadas na montagem.")
            self.record()
            self.project.cuts.pop(self.index)
            self.index=max(0,self.index-1)
            self.position=self.offset()
            self.refresh()

    def select(self,event):
        selected=self.sequence.curselection()
        if selected and self.apply():
            self.layer_index=None
            self.index=selected[0]
            self.stop()
            self.position=self.offset()
            self.refresh()

    def shortcuts(self):
        messagebox.showinfo("Atalhos do editor",
            "Espaço    Reproduzir / pausa\n←  →    Avançar ou recuar um fotograma\nShift + seta    Cinco fotogramas\n"
            "Ctrl + B    Dividir\nCtrl + D    Duplicar\nDelete    Remover\nCtrl + T    Novo título\n"
            "Ctrl + Z / Ctrl + Y    Desfazer / refazer\nCtrl + I / O / S / E    Importar / abrir / guardar / exportar\n"
            "N    Ativar ou desligar o íman\nCtrl + roda    Zoom na linha de tempo\nShift + roda    Deslocar lateralmente\n\n"
            "Arrasta as margens dos clips para cortar. Arrasta o centro para mudar de lugar. As camadas mantêm o tempo na montagem.",parent=self)

    def step(self,delta):
        self.go(self.position+delta)

    def locate(self,t):
        self.position=max(0,min(self.length()-.001,t))
        end=0
        for i,c in enumerate(self.project.cuts):
            end+=c.duration-fx.overlap(self.project.cuts,i)
            if end>self.position:
                if i!=self.index:
                    self.index=i
                    self.sequence.selection_clear(0,"end")
                    self.sequence.selection_set(i)
                    self.sequence.see(i)
                    self.form()
                    if self.player:
                        self.panel_state("disabled")
                break
        if self.player:
            self.playhead()
        else:
            self.draw()

    def go(self,t):
        if self.cut and self.apply():
            self.stop()
            self.locate(t)
            if not self.layer and self.tab in ("MOVIMENTO","MÁSCARA") and self.cut.keys:
                self.form()
            self.still()


    def show(self,image):
        w,h=self.screen.winfo_width(),self.screen.winfo_height()
        if w<10 or h<10:
            return
        scale=min(w/image.width,h/image.height)
        image=image.resize((max(1,int(image.width*scale)),max(1,int(image.height*scale))),Image.Resampling.BILINEAR)
        self.photo=ImageTk.PhotoImage(image,master=self)
        self.screen.configure(image=self.photo,text="")

    def still(self):
        raw=self.original_view()
        self.indicator.configure(text="MONITOR   /   ORIGINAL   •   Selecionar alvo" if raw else "MONITOR   /   MONTAGEM")
        if self.pending:
            self.after_cancel(self.pending)
            self.pending=None
        if self.frame_job:
            self.frame_job.cancel()
        if self.cut:
            self.pending=self.after(125,self.fetch)

    def fetch(self):
        self.pending=None
        if not self.cut or self.player or self.job:
            return
        c=self.cut
        path=self.preview or c.path
        pos=self.position if self.preview else c.start+(self.position-self.offset())*c.speed
        key=self.serial
        composition=not self.original_view()
        project=copy.deepcopy(self.project) if not self.preview and composition else None
        cursor=self.position
        task=self.frame_job=Job()
        def read():
            try:
                with tempfile.TemporaryDirectory() as folder:
                    source,t=task.still(project,cursor,folder) if project else (path,pos)
                    if task.cancelled.is_set():
                        return
                    buf=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-ss",str(max(0,t-.025)),
                        "-protocol_whitelist","file,pipe","-i",str(source),"-frames:v","1","-vf",
                        "scale=720:720:force_original_aspect_ratio=decrease","-f","image2pipe","-vcodec","png","-"],
                        stderr=subprocess.DEVNULL,timeout=10,creationflags=FLAGS)
                    if not task.cancelled.is_set():
                        self.send(("still",key,Image.open(BytesIO(buf)).convert("RGB")))
            except Exception as exc:
                if not task.cancelled.is_set():
                    self.send(("still_error",key,str(exc)))
        worker=threading.Thread(target=read,daemon=True)
        self.workers=[w for w in self.workers if w.is_alive()]+[worker]
        worker.start()

    def send(self,item):
        while not self.closed:
            try:
                self.events.put(item,timeout=.1)
                return
            except queue.Full:
                pass

    def poll(self):
        for i in range(6):
            try:
                kind,key,value=self.events.get_nowait()
            except queue.Empty:
                break
            if kind=="track":
                image,peaks,length=value
                self.track_pending.discard(key)
                thumb=ImageTk.PhotoImage(image,master=self) if image else None
                self.track_cache[key]=(thumb,peaks,length)
                if thumb:
                    self.library.pictures[key[0]]=thumb
                    self.library.draw()
                self.draw()
            elif kind=="analysis":
                if self.job is key:
                    self.note(value)
            elif kind=="job":
                self.job=None
                self.panel_state("normal")
                if isinstance(value,Exception):
                    self.note(value)
                else:
                    key(value)
            elif key==self.serial:
                if kind=="still_error":
                    self.note("Monitor • "+value)
                elif kind=="still":
                    if value is not None:
                        if not self.preview:
                            self.original,self.original_key=value,key
                        if not self.preview and not self.layer and self.tab in ("MOVIMENTO","MÁSCARA"):
                            x,y,_=self.point()
                            self.show_target(x/100,y/100)
                        else:
                            self.show(value)
                elif kind=="frame":
                    pos,img=value
                    self.locate(pos)
                    self.show(img)
                elif kind=="end":
                    self.stop()
                    self.note(value)
        if self.job and time.monotonic()>=getattr(self,"next_progress",0):
            self.next_progress=time.monotonic()+.5
            progress=self.job.fraction()
            if progress is not None:
                self.note(f"{self.job_title}   {progress:.0%}")
        if not self.closed:
            self.poll_id=self.after(12,self.poll)

    def panel_state(self,state):
        self.apply_btn.configure(state=state)
        for child in self.panel.winfo_children():
            for w in [child,*child.winfo_children()]:
                if isinstance(w,(tk.Entry,tk.Text,tk.Button,tk.OptionMenu)):
                    w.configure(state=state)

    def work(self,title,operation,done):
        self.stop()
        self.job_title=title
        self.note(title)
        self.panel_state("disabled")
        job=self.job=Job()
        def run():
            try:
                result=operation(job)
            except Exception as exc:
                result=exc
            self.send(("job",done,result))
        threading.Thread(target=run,daemon=True).start()

    def cancel(self):
        self.stop()
        if self.job:
            self.job.cancel()

    def stop(self):
        if self.frame_job:
            self.frame_job.cancel()
        self.serial+=1
        if self.player:
            self.player.cancel()
            self.player=None
            self.indicator.configure(text="MONITOR   /   PAUSA")
            self.panel_state("normal")

    def toggle_audio(self):
        resume=bool(self.player)
        self.stop()
        self.muted=not self.muted
        self.audio_btn.configure(text="Sem som" if self.muted else "Som ligado")
        if resume:
            self.play()

    def play(self):
        if not self.apply() or not self.cut:
            return
        self.stop()
        if self.position>=self.length()-.08:
            self.locate(0)
        key=self.serial
        self.indicator.configure(text="MONITOR   /   REPRODUÇÃO")
        self.note("Reprodução direta • Espaço para pausar.")
        self.panel_state("disabled")
        project=copy.deepcopy(self.project)
        start=self.position
        def emit(pos,image):
            if key==self.serial:
                self.send(("frame",key,(pos,image)))
        job=self.player=Player(emit,self.muted)
        def playback():
            try:
                job.play(project,start)
                msg=f"Fim • {job.shown} fotogramas apresentados, {job.dropped} ignorados."
            except Exception as exc:
                msg=str(exc)
            self.send(("end",key,msg))
        worker=threading.Thread(target=playback,daemon=True)
        self.workers=[w for w in self.workers if w.is_alive()]+[worker]
        worker.start()

    def speech(self,words=False):
        if not self.cut or not self.apply():
            return
        if self.cut.captions and not messagebox.askyesno("Legendas","Substituir as legendas deste segmento?",parent=self):
            return
        def done(lines):
            if not lines:
                self.note("O Whisper não detetou fala. As legendas anteriores foram preservadas.")
                return
            self.record()
            self.cut.captions=lines
            if words and self.cut.style=="Estática":
                self.cut.style="Palavra pop"
            elif not words:
                self.cut.style="Estática"
            self.refresh()
            self.note(f"{len(lines)} legendas automáticas • revê o texto e os tempos antes de exportar.")
        self.work("A transcrever a fala do segmento com Faster-Whisper Base local…",
                  lambda j:j.transcribe(self.cut,words),done)

    def enqueue_edit(self):
        if self.apply() and self.cut:
            self.master.enqueue_edit(self.project)
            self.note("Projeto enviado para a fila de processamento.")

    def export(self):
        if not self.apply() or not self.cut:
            return
        path=filedialog.asksaveasfilename(parent=self,defaultextension=".mp4",initialfile="DMGhostPT-montagem.mp4",
                                            filetypes=[("Vídeo MP4","*.mp4")])
        if path:
            def done(result):
                self.add_library(str(result))
                self.note(f"Exportado • {result}")
            self.work("A exportar MP4… O Observer continua independente.",
                      lambda j:j.render(self.project,path),done)

    def export_srt(self):
        if not self.apply() or not self.project.srt():
            return self.note("Adiciona legendas primeiro.")
        path=filedialog.asksaveasfilename(parent=self,defaultextension=".srt",filetypes=[("Legendas","*.srt")])
        if path:
            try:
                with open(path,"x",encoding="utf-8-sig") as f:
                    f.write(self.project.srt())
                self.note("Legendas exportadas.")
            except OSError as exc:
                self.note(exc)

    def save(self):
        if not self.apply() or not self.cut:
            return False
        path=filedialog.asksaveasfilename(parent=self,defaultextension=".dmgclip",filetypes=[("Projeto DMGhostPT","*.dmgclip")],
                    initialfile=Path(self.project_path).name if self.project_path else "Montagem.dmgclip")
        if not path:
            return False
        if hasattr(self.master,"lib") and self.master.lib.home in Path(path).resolve().parents:
            self.note("Escolhe uma pasta fora da biblioteca gerida para guardar uma cópia.")
            return False
        if Path(path).suffix.lower()!=".dmgclip":
            self.note("Guarda o projeto com extensão .dmgclip.")
            return False
        try:
            text=self.project.dumps()
            with tempfile.NamedTemporaryFile(mode="w",dir=Path(path).parent,encoding="utf8",delete=False) as f:
                f.write(text)
            os.replace(f.name,path)
            self.saved=text
            self.project_path=path
            self.note("Projeto guardado. Mantém os vídeos originais na mesma localização.")
            return True
        except OSError as exc:
            self.note(exc)
            return False

    def can_leave(self):
        if self.project.dumps()==self.saved and (not self.cut or self.snapshot()==self.last_form):
            return True
        choice=messagebox.askyesnocancel("Editor","Guardar as alterações antes de sair?",parent=self)
        return choice is False or (choice and self.save())

    def new_project(self):
        if self.job or not self.can_leave():
            return
        self.invalidate()
        self.project=Project()
        self.saved=self.project.dumps()
        self.project_path=None
        self.layer_index=None
        self.index=self.position=0
        self.tab="CORTE"
        self.zoom_factor=1
        self.history.clear()
        self.future.clear()
        self.refresh()
        self.note("Novo projeto. Os ficheiros da biblioteca continuam disponíveis.")

    def open_project(self,path=None):
        if self.job or not self.can_leave():
            return
        path=path or filedialog.askopenfilename(parent=self,filetypes=[("Projeto DMGhostPT","*.dmgclip")])
        if not path:
            return
        try:
            p=Project.load(path)
        except Exception as exc:
            return self.note(exc)
        self.invalidate()
        self.project=p
        self.saved=p.dumps()
        self.project_path=path
        self.tab="CORTE"
        self.layer_index=None
        self.index=self.position=0
        self.zoom_factor=1
        self.timeline.xview_moveto(0)
        self.timeline.yview_moveto(0)
        self.history.clear()
        self.future.clear()
        for c in p.cuts:
            self.tracks[c.path]=probe(c.path)[3]
            self.add_library(c.path)
        self.refresh()
        self.note(f"Projeto aberto   •   {Path(path).name}")

    def open_prompter(self):
        from teleprompter import Prompter
        self.stop()
        if self.prompter is None or not self.prompter.winfo_exists():
            self.prompter=Prompter(self)
        self.prompter.deiconify()
        self.prompter.lift()

    def close(self):
        if self.prompter is not None and self.prompter.winfo_exists() and not self.prompter.close():
            return False
        if self.job:
            self.note("Cancela o processamento ou aguarda antes de fechar.")
            return False
        self.stop()
        if not self.can_leave():
            return False
        self.closed=True
        for worker in self.workers:
            worker.join(timeout=1)
        self.after_cancel(self.poll_id)
        if self.pending:
            self.after_cancel(self.pending)
        self.destroy()
        try:
            self.temp.cleanup()
        except OSError:
            pass
        return True


