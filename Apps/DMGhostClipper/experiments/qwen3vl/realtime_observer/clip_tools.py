"""Non-destructive editing operations on source-relative time ranges."""
from dataclasses import replace
from pathlib import Path
import re
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox
from clip_render import FLAGS, VIDEO, probe, media
import portrait_mask as ai


def pauses(job,c):
    if not probe(media(c.path,VIDEO))[3]:
        raise ValueError("Não existe som para analisar.")
    cmd=["ffmpeg","-v","info","-nostdin","-ss",str(c.start),"-t",str(c.end-c.start),
         "-protocol_whitelist","file,pipe","-i",c.path,"-map",f"0:a:{c.track-1}",
         "-af","silencedetect=noise=-38dB:d=0.65","-f","null","-"]
    with subprocess.Popen(cmd,creationflags=FLAGS,stderr=subprocess.PIPE,stdout=subprocess.DEVNULL) as p:
        job.process=p
        if job.cancelled.is_set():
            job.cancel()
        err=p.communicate()[1].decode("utf8","replace")
        job.process=None
    if job.cancelled.is_set():
        raise InterruptedError("Análise cancelada.")
    if p.returncode:
        raise ValueError("Não foi possível analisar as pausas nesta faixa.")
    found=[]
    start=None
    for kind,t in re.findall(r"silence_(start|end): ([\d.]+)",err):
        pos=min(c.end,c.start+float(t))
        if kind=="start":
            start=pos
        elif start is not None and pos-start>.3:
            found.append((start+.12,pos-.12,"Pausa"))
            start=None
    return found


def subtract(c,spans):
    start=c.start
    remaining=[]
    for a,b in sorted(spans):
        a,b=max(c.start,a),min(c.end,b)
        if b<=start:
            continue
        if a-start>=.1:
            remaining.append(replace(c,start=start,end=a,transition="Corte",fade=0))
        start=max(b,start)
    if c.end-start>=.1:
        remaining.append(replace(c,start=start,transition="Corte",fade=0))
    if not remaining:
        raise ValueError("Mantém pelo menos um trecho do vídeo.")
    remaining[-1].transition=c.transition
    return remaining


class Tools:
    def speed_curve(self):
        if not self.cut or not self.apply():
            return
        c=self.cut
        if c.end-c.start<1:
            return self.note("A rampa requer pelo menos um segundo de vídeo.")
        self.stop()
        dlg=tk.Toplevel(self)
        dlg.title("Rampa de velocidade • 5 segmentos")
        dlg.configure(bg="#101723",padx=18,pady=14)
        dlg.transient(self)
        dlg.grab_set()
        tk.Label(dlg,text="Velocidade por quinto do vídeo • 0,5× a 2×",bg="#101723",fg="white").pack()
        controls=tk.Frame(dlg,bg="#101723")
        controls.pack(pady=8)
        factors=[]
        for initial in (1,1.5,.5,1.5,1):
            value=tk.DoubleVar(dlg,initial)
            factors.append(value)
            tk.Scale(controls,variable=value,from_=2,to=.5,resolution=.1,bg="#101723",fg="white",
                     highlightthickness=0,troughcolor="#334460",length=120).pack(side="left",padx=8)
        def apply_ramp():
            step=(c.end-c.start)/5
            parts=[replace(c,start=c.start+i*step,end=c.start+(i+1)*step,speed=v.get(),fade=0,
                           transition=c.transition if i==4 else "Corte") for i,v in enumerate(factors)]
            self.record()
            self.project.cuts[self.index:self.index+1]=parts
            self.position=self.offset()
            dlg.destroy()
            self.refresh()
        tk.Button(dlg,text="Aplicar em cinco cortes editáveis",command=apply_ramp,bg="#ab2042",fg="white",
                  padx=10,pady=7,relief="flat").pack()

    def replace_source(self):
        if not self.cut or not self.apply():
            return
        path=filedialog.askopenfilename(parent=self,title="Usar a montagem com outro vídeo",
            filetypes=[("Vídeos"," ".join("*"+s for s in VIDEO))])
        if not path:
            return
        try:
            path=media(path,VIDEO)
            _,_,length,tracks=probe(path)
            old=self.cut.path
            matches=[c for c in self.project.cuts if c.path==old]
            if length<max(c.end for c in matches):
                return self.note("O novo vídeo é mais curto que os cortes deste modelo.")
            if not messagebox.askyesno("Reutilizar montagem",f"Substituir {len(matches)} segmentos de {Path(old).name} na pista principal?\n\n"
                    "As legendas, o tracking e o recorte IA da fonte anterior serão retirados. As camadas mantêm as suas fontes.",parent=self):
                return
            self.record()
            for c in matches:
                c.path=path
                c.keys=[]
                c.captions=[]
                c.track=min(c.track,max(1,tracks))
                if c.key in (ai.PERSON,ai.BLUR):
                    c.key="Desligado"
                c.ai_start=c.ai_end=0
            self.tracks[path]=tracks
            self.add_library(path)
            self.project_path=None
            self.refresh()
        except Exception as exc:
            self.note(exc)

    def cut_review(self,from_words):
        if self.layer or not self.cut or not self.apply():
            return
        self.stop()
        c=self.cut
        if from_words:
            self.review_ranges([(a,b,t) for a,b,t in c.captions if a<c.end and b>c.start])
        else:
            self.work("A detetar pausas de pelo menos 0,65 s…",lambda job:pauses(job,c),self.review_ranges)

    def review_ranges(self,rows):
        if not rows:
            return self.note("Nenhum intervalo encontrado. Para editar por texto, transcreve primeiro.")
        dialog=tk.Toplevel(self)
        dialog.title("Rever cortes")
        dialog.configure(bg="#101723",padx=15,pady=12)
        dialog.transient(self)
        dialog.grab_set()
        tk.Label(dialog,text="Seleciona os intervalos a retirar do vídeo e do som.\nAs camadas adicionais mantêm os tempos absolutos.",
                 fg="white",bg="#101723",justify="left").pack(anchor="w",pady=8)
        box=tk.Listbox(dialog,selectmode="multiple",exportselection=False,width=72,height=14,
                       bg="#080e18",fg="white",selectbackground="#992348",font=("Segoe UI",10))
        box.pack(fill="both",expand=True)
        for a,b,text in rows:
            box.insert("end",f"{a:.2f} – {b:.2f} s    {text}")
        bar=tk.Frame(dialog,bg="#101723")
        bar.pack(fill="x",pady=8)
        def confirm():
            targets=[rows[i][:2] for i in box.curselection()]
            if not targets:
                return
            try:
                segments=subtract(self.cut,targets)
            except ValueError as exc:
                return messagebox.showwarning("Cortes",str(exc),parent=dialog)
            self.record()
            self.project.cuts[self.index:self.index+1]=segments
            self.position=self.offset()
            dialog.destroy()
            self.tab="CORTE"
            self.refresh()
            self.note("Cortes aplicados. Ctrl + Z desfaz a operação.")
        for title,fn in [("Selecionar tudo",lambda:box.select_set(0,"end")),("Cancelar",dialog.destroy),("Aplicar cortes",confirm)]:
            tk.Button(bar,text=title,command=fn,bg="#26364a",fg="white",padx=10,pady=6,relief="flat").pack(side="left",padx=4)

