"""In-app prompter and camera studio. The script never enters the capture graph."""
from datetime import timedelta
import queue
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
import camera_recorder as rec

BG="#090d15"
PANEL="#121b2a"
FIELD="#233248"
TEXT="#f1f5ff"
DIM="#aab9cf"
MINT="#4de2c2"
RED="#b51d40"


def btn(parent,title,action,color=FIELD,side="left"):
    b=tk.Button(parent,text=title,bg=color,fg=TEXT,activebackground="#384866",activeforeground=TEXT,
                cursor="hand2",font=("Segoe UI",9,"bold"),padx=9,pady=6,bd=0,command=action)
    b.pack(side=side,padx=3,pady=3)
    return b


def tag(parent,text="",color=DIM):
    return tk.Label(parent,bg=parent["bg"],fg=color,font=("Segoe UI",9,"bold"),text=text,anchor="w")


class Prompter(tk.Toplevel):
    def __init__(self,editor):
        super().__init__(editor)
        self.editor=editor
        self.title("DMGhostPT Clipper   •   Teleponto e câmara")
        self.configure(bg=BG)
        self.geometry(f"{min(1300,self.winfo_screenwidth()-32)}x{min(870,self.winfo_screenheight()-90)}+10+10")
        self.minsize(975,650)
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.capture=None
        self.pending=False
        self.deadline=None
        self.started=False
        self.offset=0.
        self.limit=1.
        self.playing=False
        self.reading=False
        self.saved=""
        self.camera_map={}
        self.mic_map={}
        self.scans=queue.Queue()
        self.latest=None
        self.folder=Path.home()/"Videos"/"DMGhostPT Clipper"/"Teleponto"
        self.size=tk.IntVar(self,34)
        self.pace=tk.IntVar(self,60)
        self.full=False
        self.focus_mode=False
        self.last=time.monotonic()
        self.last_clock=""
        header=tk.Frame(self,bg=BG)
        header.pack(fill="x",padx=10,pady=4)
        tag(header,"TELEPONTO",MINT).pack(side="left",padx=8)
        self.edit_btn=btn(header,"Ler guião",self.toggle)
        btn(header,"Abrir TXT",self.load)
        btn(header,"Guardar TXT",self.save)
        btn(header,"Ecrã inteiro  F11",self.fullscreen,side="right")
        self.focus_btn=btn(header,"Só texto",self.focus_view,side="right")
        self.clock=tag(header,"●  EM ESPERA")
        self.clock.pack(side="right",padx=10)
        self.status=tag(self)
        self.status.configure(wraplength=935,justify="left")
        self.status.pack(fill="x",side="bottom",padx=14,pady=5)
        self.devices_panel=tk.Frame(self,bg=PANEL,padx=10,pady=8)
        self.devices_panel.pack(side="bottom",fill="x",padx=10)
        self.monitor=tk.Label(self.devices_panel,bg="#040608",fg=DIM,text="Câmara desligada",
                              font=("Segoe UI",11),bd=0)
        self.monitor.place(x=0,y=0,width=320,height=180)
        grid=tk.Frame(self.devices_panel,bg=PANEL,height=180)
        grid.pack(fill="x",padx=(332,0))
        grid.columnconfigure(1,weight=1)
        self.fields=[]
        for i,name in enumerate(("Câmara","Microfone","Resolução")):
            tag(grid,name).grid(row=i,column=0,sticky="w",padx=(0,8))
            field=ttk.Combobox(grid,state="readonly",font=("Segoe UI",10),width=30)
            field.grid(row=i,column=1,sticky="ew",pady=4)
            self.fields.append(field)
        self.camera,self.mic,self.mode=self.fields
        self.mode.configure(values=list(rec.MODES))
        self.mode.current(0)
        self.scan_btn=btn_holder=tk.Button(grid,text="Atualizar",bg=FIELD,fg=TEXT,relief="flat",command=self.scan)
        btn_holder.grid(row=0,column=2,padx=6)
        self.folder_btn=tk.Button(grid,text="Pasta…",bg=FIELD,fg=TEXT,relief="flat",command=self.choose_folder)
        self.folder_btn.grid(row=2,column=2,padx=6)
        self.path_label=tag(grid,str(self.folder))
        self.path_label.grid(row=3,column=0,columnspan=3,sticky="ew",pady=4)
        self.path_label.configure(width=1)
        actions=tk.Frame(grid,bg=PANEL)
        actions.grid(row=4,column=0,columnspan=3,sticky="ew",pady=5)
        self.preview_btn=btn(actions,"Testar câmara",self.preview)
        self.send_btn=btn(actions,"Adicionar à montagem",self.send)
        self.send_btn.configure(state="disabled")
        tag(actions,"Contagem (s)").pack(side="left",padx=6)
        self.delay=ttk.Combobox(actions,values=["0","3","5","10"],state="readonly",width=4)
        self.delay.current(1)
        self.delay.pack(side="left")
        tune=tk.Frame(grid,bg=PANEL)
        tune.grid(row=5,column=0,columnspan=3,sticky="ew")
        tag(tune,"Perfil").pack(side="left")
        self.profile=ttk.Combobox(tune,values=rec.PROFILES,state="disabled",width=22)
        self.profile.set("Original")
        self.profile.pack(side="left",padx=6)
        self.level=ttk.Combobox(tune,values=rec.LEVELS,state="disabled",width=12)
        self.level.set("Equilibrado")
        self.level.pack(side="left",padx=2)
        self.profile.bind("<<ComboboxSelected>>",lambda _:self.lock())
        self.camera.bind("<<ComboboxSelected>>",lambda _:self.lock())
        self.mic.bind("<<ComboboxSelected>>",lambda _:self.lock())
        self.normalize=tk.BooleanVar(self,True)
        self.norm_btn=tk.Checkbutton(tune,text="Normalizar áudio",variable=self.normalize,
                    bg=PANEL,fg=TEXT,selectcolor=FIELD,activebackground=PANEL,activeforeground=MINT)
        self.norm_btn.pack(side="left",padx=6)
        self.devices_panel.configure(height=235)
        self.devices_panel.pack_propagate(False)
        controls=tk.Frame(self,bg=PANEL,padx=6)
        controls.pack(side="bottom",fill="x",padx=10,pady=7)
        self.play_btn=btn(controls,"▶ Ler",self.pause)
        btn(controls,"↺ Início",self.rewind)
        for label,var,lo,hi in [("Letra",self.size,18,76),("Velocidade",self.pace,10,200)]:
            tag(controls,label).pack(side="left",padx=4)
            scale=tk.Scale(controls,orient="horizontal",from_=lo,to=hi,variable=var,length=120,
                           bg=PANEL,fg=TEXT,troughcolor=FIELD,highlightthickness=0,bd=0,sliderlength=14)
            scale.pack(side="left",pady=4)
        self.size.trace_add("write",lambda *_:self.layout())
        self.stop_btn=btn(controls,"■ Parar",self.stop,side="right")
        self.stop_btn.configure(state="disabled")
        self.record_btn=btn(controls,"● GRAVAR",self.record,RED,"right")
        self.area=tk.Frame(self,bg="#040608")
        self.area.pack(fill="both",expand=True,padx=10)
        self.script=tk.Text(self.area,wrap="word",undo=True,fg=TEXT,bg="#080c12",insertbackground=MINT,
                            padx=35,pady=18,font=("Segoe UI",18),relief="flat",spacing3=8)
        self.script.pack(fill="both",expand=True)
        self.reader=tk.Canvas(self.area,bg="#030507",highlightthickness=0)
        self.reader.bind("<Configure>",lambda e:self.layout())
        self.reader.bind("<MouseWheel>",lambda e:self.shift(-e.delta*.6))
        self.reader.bind("<Button-1>",lambda e:self.pause())
        self.bind("<F11>",lambda e:self.fullscreen())
        self.bind("<Escape>",lambda e:self.escape())
        self.bind("<KeyPress>",self.key)
        self.scan()
        self.note("Escreve ou cola o guião acima. O teste abre só a câmara. A gravação usa a entrada de som escolhida.")
        self.timer=self.after(30,self.tick)
        self.script.focus_set()

    def note(self,msg):
        self.status.configure(text=str(msg))

    def text(self):
        return self.script.get("1.0","end-1c")

    def scan(self):
        if self.capture or self.pending:
            return
        self.pending=True
        self.lock()
        def find():
            try:
                self.scans.put(rec.devices())
            except Exception as exc:
                self.scans.put(exc)
        threading.Thread(target=find,daemon=True).start()

    def populate(self,found):
        self.pending=False
        if isinstance(found,Exception):
            self.note(found)
            found={"video":[],"audio":[]}
        self.camera_map={d.name:d for d in found["video"]}
        self.mic_map={"Sem microfone":None,**{d.name:d for d in found["audio"]}}
        for widget,items in [(self.camera,self.camera_map),(self.mic,self.mic_map)]:
            old=widget.get()
            widget.configure(values=list(items))
            widget.set(old if old in items else next(iter(items),""))
        if not self.camera_map:
            self.note("Sem câmaras disponíveis. Podes usar o teleponto e atualizar a lista depois.")
        self.lock()

    def lock(self):
        busy=self.pending or self.capture is not None or self.deadline is not None
        camera=self.camera_map.get(self.camera.get())
        if not camera or not rec.is_w8gs(camera):
            self.profile.set("Original")
        self.profile.configure(state="readonly" if not busy and camera and rec.is_w8gs(camera) else "disabled")
        lighting=bool(camera and rec.is_w8gs(camera) and self.profile.get() in (rec.PORTRAIT,rec.PORTRAIT_30,rec.PROFILES[0]))
        if not lighting:
            self.level.set("")
        elif not self.level.get():
            self.level.set("Equilibrado")
        self.level.configure(state="readonly" if lighting and not busy else "disabled")
        self.norm_btn.configure(state="normal" if not busy and self.mic_map.get(self.mic.get()) else "disabled")
        for widget in self.fields+[self.delay]:
            widget.configure(state="disabled" if busy else "readonly")
        for widget in (self.folder_btn,self.scan_btn):
            widget.configure(state="disabled" if busy else "normal")
        for widget in (self.preview_btn,self.record_btn):
            widget.configure(state="disabled" if busy or not self.camera_map else "normal")
        self.send_btn.configure(state="normal" if not busy and self.latest else "disabled")
        self.stop_btn.configure(state="normal" if self.capture or self.deadline is not None else "disabled")

    def choose_folder(self):
        selected=filedialog.askdirectory(parent=self,title="Guardar gravações em…")
        if selected:
            self.folder=Path(selected)
            self.path_label.configure(text=str(self.folder))

    def load(self):
        if not self.can_leave():
            return
        path=filedialog.askopenfilename(parent=self,filetypes=[("Texto UTF-8","*.txt")])
        if path:
            try:
                self.saved=Path(path).read_text("utf-8-sig")
            except (OSError,UnicodeError) as exc:
                return self.note(exc)
            self.script.delete("1.0","end")
            self.script.insert("1.0",self.saved)
            self.rewind()
            if self.reading:
                self.layout()

    def save(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension=".txt",filetypes=[("Texto UTF-8","*.txt")])
        if path:
            try:
                if Path(path).suffix.lower()!=".txt":
                    raise ValueError("Escolhe um nome com extensão .txt.")
                Path(path).write_text(self.text(),"utf8")
                self.saved=self.text()
                self.note("Guião guardado.")
                return True
            except (ValueError,OSError) as exc:
                self.note(exc)
        return False

    def toggle(self):
        self.set_play(False)
        self.reading=not self.reading
        if self.reading:
            self.script.pack_forget()
            self.reader.pack(fill="both",expand=True)
            self.reader.focus_set()
            self.edit_btn.configure(text="Editar guião")
            self.layout()
        else:
            self.reader.pack_forget()
            self.script.pack(fill="both",expand=True)
            self.script.focus_set()
            self.edit_btn.configure(text="Ler guião")

    def layout(self):
        if not self.reading:
            return
        canvas=self.reader
        width,height=canvas.winfo_width(),canvas.winfo_height()
        if width<10:
            return
        progress=self.offset/self.limit
        canvas.delete("all")
        y=int(height*.23)
        self.anchor=y
        self.lines=canvas.create_text(width//2,y,anchor="n",justify="center",width=int(width*.81),
                        text=self.text() or "Sem guião",fill=TEXT,font=("Segoe UI",self.size.get(),"bold"),
                        tags="text")
        bounds=canvas.bbox(self.lines)
        self.limit=max(1,bounds[3]-bounds[1])
        self.offset=progress*self.limit
        self.shift(0)
        y+=self.size.get()*.86
        for x,d in ((12,1),(width-12,-1)):
            canvas.create_polygon(x,y-10,x+16*d,y,x,y+10,fill=MINT)

    def shift(self,amount):
        if self.reading and hasattr(self,"lines"):
            self.offset=max(0,min(self.limit,self.offset+amount))
            self.reader.coords(self.lines,self.reader.winfo_width()//2,self.anchor-self.offset)
            if self.offset>=self.limit:
                self.set_play(False)

    def set_play(self,on):
        self.playing=on
        self.play_btn.configure(text="Ⅱ Pausa" if on else "▶ Ler")

    def pause(self):
        if not self.reading:
            self.toggle()
        if self.offset>=self.limit:
            self.rewind()
        self.set_play(not self.playing)

    def rewind(self):
        self.offset=0
        self.shift(0)

    def key(self,event):
        if not self.reading or event.widget is not self.reader:
            return
        if event.keysym=="space":
            self.pause()
        elif event.keysym in ("Up","Down"):
            self.shift(-80 if event.keysym=="Up" else 80)
        elif event.keysym=="Home":
            self.rewind()

    def fullscreen(self):
        self.full=not self.full
        self.attributes("-fullscreen",self.full)

    def focus_view(self):
        self.focus_mode=not self.focus_mode
        self.focus_btn.configure(text="Mostrar câmara" if self.focus_mode else "Só texto")
        if self.focus_mode:
            self.devices_panel.pack_forget()
        else:
            self.devices_panel.pack(side="bottom",fill="x",padx=10,after=self.status)

    def escape(self):
        if self.full:
            self.fullscreen()
        elif self.focus_mode:
            self.focus_view()

    def preview(self):
        self.begin(False)

    def record(self):
        if self.capture or self.deadline is not None:
            return
        if self.text().strip() and not self.reading:
            self.toggle()
        self.set_play(False)
        if self.offset>=self.limit:
            self.rewind()
        self.deadline=time.monotonic()+int(self.delay.get())
        self.lock()
        self.note("A gravação vai começar. Usa Parar para cancelar.")

    def begin(self,recording):
        self.deadline=None
        try:
            camera=self.camera_map[self.camera.get()]
            mic=self.mic_map[self.mic.get()] if recording else None
            path=rec.destination(self.folder) if recording else None
            profile=self.profile.get() if rec.is_w8gs(camera) else "Original"
            source=rec.inputs(camera,mic,self.mode.get(),profile)
            self.capture=rec.Capture(source,path,"0:a:0" if mic else None,camera,profile,self.normalize.get(),self.level.get())
            self.started=False
            self.capture.start()
            self.clock.configure(text="A LIGAR…",fg=DIM)
            self.note("Rosto • exposição da câmara, FPS variáveis. A iniciar…" if profile==rec.PORTRAIT else "A abrir os dispositivos selecionados…")
        except Exception as exc:
            self.capture=None
            self.note(exc)
        self.lock()

    def stop(self):
        self.set_play(False)
        self.deadline=None
        if self.capture:
            self.capture.stop()
            self.stop_btn.configure(state="disabled")
            self.clock.configure(text="A TERMINAR…",fg=DIM)
        else:
            self.clock.configure(text="●  EM ESPERA",fg=DIM)
            self.note("Contagem cancelada.")
            self.lock()

    def tick(self):
        now=time.monotonic()
        dt=now-self.last
        self.last=now
        if self.pending and not self.scans.empty():
            self.populate(self.scans.get_nowait())
        if self.deadline is not None:
            if now>=self.deadline:
                self.begin(True)
            else:
                self.clock.configure(text=f"EM {int(self.deadline-now)+1} s",fg=MINT)
        if self.playing:
            self.shift(dt*self.pace.get())
        c=self.capture
        if c:
            if not c.frames.empty():
                frame=Image.frombytes("RGB",(rec.WIDTH,rec.HEIGHT),c.frames.get_nowait())
                self.photo=ImageTk.PhotoImage(frame.resize((320,180)),master=self)
                self.monitor.configure(image=self.photo,text="")
                if not self.started and not c.stop_event.is_set():
                    self.started=True
                    if c.target:
                        self.note("A gravar  •  "+self.camera.get()+"  •  "+self.mic.get())
                        if self.text().strip() and self.reading:
                            self.set_play(True)
                            self.reader.focus_set()
                    else:
                        self.clock.configure(text="TESTE",fg=MINT)
                        self.note("Pré-visualização sem gravação ou som. Carrega em Parar antes de gravar.")
            if c.target and self.started and not c.stop_event.is_set():
                self.clock.configure(text="● REC  "+str(timedelta(seconds=int(now-c.started))),fg="#ff627d")
            if not c.finished.empty():
                path,error=c.finished.get_nowait()
                self.capture=None
                self.set_play(False)
                self.monitor.configure(image="",text="Câmara desligada")
                self.photo=None
                self.clock.configure(text="●  EM ESPERA",fg=DIM)
                if path:
                    self.latest=path
                    self.editor.add_library(str(path))
                    self.note(f"Guardado na biblioteca • {path}")
                else:
                    self.note(error or "Câmara desligada.")
                self.lock()
        self.timer=self.after(25,self.tick)

    def send(self):
        if self.latest and self.editor.apply():
            self.editor.add([str(self.latest)])
            self.editor.lift()
            self.note("Vídeo enviado ao editor.")

    def can_leave(self):
        if self.text()==self.saved:
            return True
        choice=messagebox.askyesnocancel("Teleponto","Guardar o guião antes de sair?",parent=self)
        return choice is False or (choice and self.save())

    def close(self):
        if self.capture or self.deadline is not None:
            self.lift()
            self.note("Carrega em Parar e espera que a câmara desligue antes de fechar.")
            return False
        if not self.can_leave():
            return False
        self.after_cancel(self.timer)
        self.destroy()
        return True

