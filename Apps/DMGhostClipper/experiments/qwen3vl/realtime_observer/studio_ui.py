"""Portuguese presentation layer for the Creator desktop app."""
import io
import json
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from PIL import Image, ImageTk
from studio_core import DEFAULTS

BG, SIDE, PANEL, CARD = "#05070b", "#080b12", "#0c111a", "#111925"
FG, MUTED, RED, GREEN, GOLD = "#f4f6fa", "#a2afc0", "#ff263d", "#58f56b", "#f5b942"
LINE = "#222e3e"
GROUPS = [
    ("Início", "\ue80f", ["Dashboard"]),
    ("Gravações", "\ue714", ["Gravações","Partidas","Eventos detetados","Biblioteca"]),
    ("Clips", "\ue8b2", ["Clips candidatos","Editor","Conteúdos prontos","Publicação"]),
    ("Processamento", "\ue8fd", ["Fila de processamento"]),
    ("Definições", "\ue713", ["Configurações","IA","Content DNA"]),
    ("Diagnóstico", "\ue9d9", ["Diagnóstico e logs"])
]
NAMES = {"Dashboard":"Monitorização", "Content DNA":"Estilo dos clips","IA":"Deteção e IA",
         "Configurações":"Gravação","Biblioteca":"Tudo","Eventos detetados":"Eventos",
         "Clips candidatos":"Sugestões","Conteúdos prontos":"Prontos","Publicação":"Aprovação",
         "Fila de processamento":"Processamento","Diagnóstico e logs":"Diagnóstico"}
WORDS = dict(CombatEvent="Evento",CandidateQueue="Sugestão",HudState="Estado do jogo",
    EditProject="Projeto",LiveCandidate="Direto",MatchSession="Partida",HighlightCandidate="Clip",
    pending="Por rever",accepted="Confirmado",failed="Erro",running="Em curso",
    done="Concluído",rejected="Rejeitado",cancelled="Cancelado",selected="Selecionado",
    info="Informação",warning="Aviso",error="Erro",action="Ação",elimination="Eliminação",
    double_kill="Dupla",triple_kill="Tripla",quad_kill="Quádrupla",enemy_killed="Inimigo eliminado",
    multi_kill="Eliminação múltipla",victory="Vitória",squad_wipe="Equipa eliminada",
    exceptional="Jogada excecional",funny="Engraçado",unexpected="Inesperado",
    analyse="Análise",render="Exportação",live_review="Revisão",unconfirmed="Por confirmar",
    recordings="Gravações",exports="Exportações",models="Modelos",cache="Temporários",data="Dados")
WORDS["import"]="Importação"


def txt(p, text="", size=10, color=FG, bold=False, **kw):
    return tk.Label(p,text=text,bg=p["bg"],fg=color,anchor="w",justify="left",
                    font=("Segoe UI",size,"bold" if bold else "normal"),**kw)




def montage_prompt(app, row):
    from studio_matches import decide
    from clip_editor import Editor
    if getattr(app,"montage_window",None) and app.montage_window.winfo_exists():
        app.montage_window.lift()
        return
    lib = app.lib
    win = app.montage_window = tk.Toplevel(app)
    win.title("DMGhostPT · Montagem")
    win.configure(bg=PANEL,padx=24,pady=22)
    win.resizable(False,False)
    win.transient(app)
    def line(text, size=11, color=FG):
        tk.Label(win,text=text,wraplength=520,justify="left",bg=PANEL,fg=color,
                 font=("Segoe UI",size,"bold" if size>12 else "normal")).pack(anchor="w",pady=5)
    line("DMGhostPT   /   WARZONE",10,RED)
    state=row["state"]
    if state=="review":
        line("Confirmar gravação",17)
        line("Não foi possível identificar uma única gravação vertical. Seleciona o original em Gravações e escolhe Criar edição.")
        def review():
            lib.change("update montages set state='manual' where id=?",row["id"])
            win.destroy()
            app.show("Gravações")
        btn(win,"Ver gravações",review,True).pack(anchor="w")
        win.protocol("WM_DELETE_WINDOW",review)
        return
    asset=row["asset"]
    media=lib.get(asset)
    if state=="ready":
        line("Montagem pronta para revisão",17)
        pack=lib.get(row["project"]+":package")
        line(f'{Path(media["path"]).name}   ·   {pack["qc"]["duration"]:.1f} s')
        from clip_render import Project
        project=Project.load(lib.get(row["project"])["path"])
        if any(c.captions for c in project.cuts):
            line("Legendas automáticas · confirma o texto em Editar cortes antes de publicar.",color=GOLD)
        else:
            line("Sem legendas · não foi transcrita fala nos cortes selecionados.",color=GOLD)
        def close():
            lib.change("update montages set notified=1 where id=?",row["id"])
            win.destroy()
        def preview(edit):
            path=lib.get(row["project"])["path"] if edit else pack["path"]
            if edit:
                Editor(app,[media["path"]]).open_project(path)
            else:
                from clip_render import media as local_media,VIDEO
                import os
                os.startfile(local_media(path,VIDEO))
            close()
        bar=tk.Frame(win,bg=PANEL)
        bar.pack(pady=(15,0))
        for title,fn in [("Ver montagem",lambda:preview(False)),("Editar cortes",lambda:preview(True)),("Fechar",close)]:
            btn(bar,title,fn,title=="Ver montagem").pack(side="left",padx=3)
        win.protocol("WM_DELETE_WINDOW",close)
        return
    if state not in ("pending","later","declined"):
        line(row["stage"] or "Na fila",15)
        line("Consulta a fila de processamento para ver o progresso ou repetir uma tarefa que falhou.")
        return
    line("PARTIDA TERMINADA!" if row["started"] else "Criar montagem",18)
    line(f'{Path(media["path"]).name}   ·   {media["width"]} × {media["height"]}',10,MUTED)
    line("A gravação está disponível. Queres que o DMGhostPT Creator analise esta gravação e prepare uma montagem automática com os melhores momentos?")
    line("Duração automática · Todos os combates confirmados e a vitória, sem limite de tempo.",10,MUTED)
    def answer(value):
        decide(lib,row["id"],value)
        win.destroy()
        if value=="queued":
            app.show("Fila de processamento")
    bar=tk.Frame(win,bg=PANEL)
    bar.pack(pady=(20,0))
    for title,value in [("CRIAR EDIÇÃO","queued"),("MAIS TARDE","later"),("NÃO, OBRIGADO","declined")]:
        btn(bar,title,lambda v=value:answer(v),value=="queued").pack(side="left",padx=3)
    win.protocol("WM_DELETE_WINDOW",lambda:answer("later"))


def check_montages(app):
    if getattr(app,"montage_window",None) and app.montage_window.winfo_exists():
        return
    rows=app.lib.rows("""select * from montages where state in ('pending','review')
        or (state='ready' and notified=0) order by rowid limit 1""")
    if rows:
        montage_prompt(app,rows[0])


def btn(p, title, action, primary=False):
    bg=RED if primary else CARD
    b=tk.Button(p,text=title,command=action,bg=bg,fg=FG,activebackground="#982338" if primary else LINE,
        activeforeground=FG,relief="flat",bd=0,padx=15,pady=9,cursor="hand2",font=("Segoe UI",10,"bold"))
    b.bind("<Enter>",lambda e:b.configure(bg="#db1d34" if primary else LINE))
    b.bind("<Leave>",lambda e:b.configure(bg=bg))
    return b


def sidebar(a,base):
    side=tk.Frame(a,bg=SIDE,width=208)
    side.pack(side="left",fill="y")
    side.pack_propagate(False)
    brand=tk.Frame(side,bg=SIDE)
    brand.pack(fill="x",padx=18,pady=(26,18))
    icon=base/"assets/event-skull.png"
    if icon.exists():
        a.skull=ImageTk.PhotoImage(Image.open(icon).resize((41,41),Image.Resampling.LANCZOS))
        tk.Label(brand,image=a.skull,bg=SIDE).pack(anchor="w",pady=(0,8))
    txt(brand,"DMGHOSTPT",18,FG,True).pack(anchor="w")
    txt(brand,"CREATOR   ///",10,RED,True).pack(anchor="w")
    tk.Frame(side,bg=RED,height=2).pack(fill="x",padx=20)
    for i,(name,code,pages) in enumerate(GROUPS):
        if i in (0,4):
            txt(side,"ESTÚDIO" if not i else "SISTEMA",8,MUTED,True).pack(anchor="w",padx=20,pady=(21,8))
        r=tk.Frame(side,bg=SIDE)
        r.pack(fill="x",padx=9,pady=2)
        mark=tk.Frame(r,width=3,bg=SIDE)
        mark.pack(side="left",fill="y")
        b=tk.Button(r,text=code,bg=SIDE,fg=MUTED,font=("Segoe MDL2 Assets",13),bd=0,
                    command=lambda n=pages[0]:a.show(n),cursor="hand2",width=3,activebackground=CARD,activeforeground=FG)
        b.pack(side="left",fill="y")
        title=tk.Button(r,text=name,bg=SIDE,fg=FG,anchor="w",bd=0,pady=10,cursor="hand2",
                        command=b.invoke,font=("Segoe UI",11,"bold"),activebackground=CARD,activeforeground=FG)
        title.pack(fill="x")
        a.buttons[name]=(mark,b,title)
    txt(side,"AUTONOMOUS CREATOR",8,MUTED,True).pack(side="bottom",pady=16)
    a.sources=[]
    a.recording=False
    a.owned=False
    a.buffer=False
    a.notice=""
    a.saved=None
    a.bind("<MouseWheel>",lambda e:scroll(a,e))


def scroll(a,e):
    if a.page in DEFAULTS and hasattr(a,"options") and a.options.winfo_exists():
        if a.options.yview()!=(0.0,1.0):
            a.options.yview_scroll(-int(e.delta/120)*2,"units")


def header(a,page):
    for name,_,pages in GROUPS:
        mark,icon,title=a.buttons[name]
        on=page in pages
        mark.config(bg=RED if on else SIDE)
        icon.config(bg=CARD if on else SIDE,fg=RED if on else MUTED)
        title.config(bg=CARD if on else SIDE,fg=FG if on else MUTED)
        if on:
            active=pages
            heading=name if len(pages)>1 else NAMES.get(page,page)
    r=tk.Frame(a.content,bg=BG)
    r.pack(fill="x",pady=(9,14))
    txt(r,heading,22,FG,True).pack(side="left")
    if len(active)>1:
        for n in reversed(active):
            b=btn(r,NAMES.get(n,n),lambda n=n:a.show(n),n==page)
            b.pack(side="right",padx=(5,0))


def match_display(state, now, clock):
    if not state:
        return "A ligar ao OBS","A iniciar a deteção",GOLD
    if state.get("fault") or clock-state["updated"]>8:
        return "Deteção em pausa","Verifica o aviso no rodapé",GOLD
    if not state["signal"]:
        return "Sem sinal da Elgato","À espera da imagem do jogo",GOLD
    if "pausado" in state["plan"] or "Confirma" in state["plan"]:
        return "Deteção em pausa","Confirma a fonte no OBS",GOLD
    count=state["moments"]
    total=f"{count} momento" + ("" if count==1 else "s")
    if state["end"] and 0<=now-state["end"]<30:
        return "Fim de jogo",total+" · partida terminada",GREEN
    if state["due"] is not None:
        left=max(0,int(state["due"]-clock+.99))
        return "Momento detetado",f"Pedido de Backtrack em {left} s",GOLD
    if state["events"]:
        at,label,tone=state["events"][0]
        if now-at<5 and label!="Fim de jogo":
            if label=="Backtrack pedido":
                return label,"A aguardar o ficheiro",GOLD
            if label=="Backtrack guardado":
                return label,"Ficheiro verificado",GREEN
            if tone=="warn":
                return label,"Verifica o Aitum e o disco",GOLD
    if state["start"] and not state["end"]:
        if state["checking"]:
            return "A confirmar o fim",total,GOLD
        if "repetição" in state["plan"]:
            return "Jogo em curso","Menu ou repetição · pausa",GOLD
        if state["waiting"]:
            return "Jogo em curso","A verificar Backtracks",GREEN
        return ("Jogo iniciado" if now-state["start"]<6 else "Jogo em curso"),total+" detetado"+("" if count==1 else "s"),GREEN
    return "À espera de jogo","A procurar o início da partida",MUTED


def update_match(a):
    state=a.match_state
    now=time.time()
    title,detail,color=match_display(state,now,time.monotonic())
    start=state.get("start")
    elapsed=max(0,int((state.get("end") or now)-start)) if start else 0
    timer=f"{elapsed//60:02d}:{elapsed%60:02d}" if start and not state["end"] else "00:00"
    events=state.get("events",())
    key=(title,detail,color,timer,events)
    if getattr(a,"last_match_view",None)==key:
        return
    a.last_match_view=key
    a.match_title.config(text=title,fg=color)
    a.match_detail.config(text=detail)
    a.match_time.config(text=timer)
    for i,(stamp,line) in enumerate(a.match_rows):
        if i<len(events):
            at,label,tone=events[i]
            stamp.config(text=time.strftime("%H:%M:%S",time.localtime(at)))
            line.config(text=label,fg={"ok":GREEN,"moment":FG,"warn":GOLD}.get(tone,MUTED))
        else:
            stamp.config(text="")
            line.config(text="Sem eventos ainda" if not i else "",fg=MUTED)


def match_panel(a,panel):
    box=tk.Frame(panel,bg=CARD,padx=10,pady=8)
    box.pack(fill="x",pady=(0,10))
    head=tk.Frame(box,bg=CARD)
    head.pack(fill="x")
    txt(head,"PARTIDA",9,MUTED,True).pack(side="left")
    a.match_time=txt(head,"",10,FG,True)
    a.match_time.pack(side="right")
    a.match_title=txt(box,"",13,FG,True)
    a.match_title.pack(fill="x",pady=(3,0))
    a.match_detail=txt(box,"",9,MUTED)
    a.match_detail.pack(fill="x")
    a.last_match_view=None


def activity_panel(a,panel):
    history=tk.Frame(panel,bg=PANEL)
    history.pack(fill="both",expand=True,pady=(8,0))
    heading=txt(history,"ATIVIDADE RECENTE",9,MUTED,True)
    def fit_history(event):
        if event.height<88:
            heading.pack_forget()
        elif not heading.winfo_manager():
            heading.pack(before=a.match_rows[0][0].master,fill="x",pady=(2,4))
    history.bind("<Configure>",fit_history)
    a.match_rows=[]
    for _ in range(6):
        row=tk.Frame(history,bg=PANEL)
        row.pack(fill="x",pady=2)
        stamp=txt(row,"",9,MUTED)
        stamp.pack(side="left",padx=(0,7))
        line=txt(row,"",9,FG)
        line.pack(side="left")
        a.match_rows.append((stamp,line))
    update_match(a)


def dashboard(a):
    parent=a.content
    box=tk.Frame(parent,bg=BG)
    box.pack(fill="both",expand=True,pady=(0,14))
    panel=tk.Frame(box,bg=PANEL,width=266,padx=16,pady=14)
    panel.pack(side="right",fill="y",padx=(14,0))
    panel.pack_propagate(False)
    match_panel(a,panel)
    a.capture_choice=tk.StringVar(panel,value=a.lib.settings()["Configurações"]["capture_mode"])
    def switch_mode():
        cfg=a.lib.settings()["Configurações"]
        try:
            a.lib.configure("Configurações",dict(cfg,capture_mode=a.capture_choice.get()))
        except ValueError as exc:
            a.capture_choice.set(cfg["capture_mode"])
            messagebox.showwarning("Modo de captura",str(exc))
    modes=tk.Frame(panel,bg=PANEL)
    modes.pack(fill="x",pady=(0,6))
    a.mode_buttons=[]
    for mode in ("Gravação","Backtrack"):
        button=tk.Radiobutton(modes,text=mode,variable=a.capture_choice,value=mode,
            command=switch_mode,indicatoron=False,bg=CARD,fg=FG,selectcolor=RED,
            relief="flat",pady=6)
        button.pack(side="left",expand=True,fill="x")
        a.mode_buttons.append(button)
    a.record_btn=btn(panel,"Iniciar gravação",lambda:send(a,"StopRecord" if a.recording else "StartRecord"),True)
    a.record_btn.pack(fill="x",pady=(0,6))
    a.clip_btn=btn(panel,"Guardar Backtrack",lambda:send(a,"backtrack"))
    a.clip_btn.pack(fill="x")
    a.feedback=txt(panel,"",9,MUTED,wraplength=230)
    a.feedback_anchor=tk.Frame(panel,bg=PANEL,height=4)
    a.feedback_anchor.pack(fill="x")
    tk.Frame(panel,bg=LINE,height=1).pack(fill="x")
    a.lights=[]
    for name in ("OBS","Deteção","Backtrack"):
        r=tk.Frame(panel,bg=PANEL)
        r.pack(fill="x",pady=(5,0))
        txt(r,name,10,FG,True).pack(side="left")
        light=txt(r,"",10,MUTED)
        light.pack(side="right")
        a.lights.append(light)
    btn(panel,"Definições de gravação",lambda:a.show("Configurações")).pack(side="bottom",fill="x",pady=(6,0))
    activity_panel(a,panel)
    view=tk.Frame(box,bg=PANEL)
    view.pack(fill="both",expand=True)
    top=tk.Frame(view,bg=PANEL)
    top.pack(fill="x",padx=12,pady=8)
    a.source_title=txt(top,"",10,FG,True)
    a.source_title.pack(side="left")
    from studio_preview import MODES,show_preview
    mode=ttk.Combobox(top,state="readonly",values=list(MODES),width=21)
    mode.set(next(k for k,v in MODES.items() if v==a.player.mode))
    def choose(_):
        a.player.mode=MODES[mode.get()]
        a.preview_mode.write_text(str(a.player.mode))
    mode.bind("<<ComboboxSelected>>",choose)
    mode.bind("<MouseWheel>",lambda e:"break")
    mode.pack(side="right")
    a.preview_info=txt(top,"",9,MUTED)
    a.preview_info.pack(side="right",padx=8)
    a.screen=tk.Canvas(view,bg="#080c13",highlightthickness=0,cursor="hand2")
    a.screen.pack(fill="both",expand=True,padx=2)
    a.screen.bind("<Button-1>",lambda e:a.show_source())
    a.hint=txt(view,"",10,MUTED,wraplength=505)
    a.hint.pack(fill="x",padx=12,pady=9)
    row=tk.Frame(parent,bg=BG)
    row.pack(fill="x")
    a.metrics=[]
    for i,(name,page) in enumerate([("Gravações","Gravações"),("Clips sugeridos","Clips candidatos"),("Prontos para rever","Conteúdos prontos")]):
        row.columnconfigure(i,weight=1,uniform="stats")
        b=btn(row,name,lambda p=page:a.show(p))
        b.grid(row=0,column=i,sticky="ew",padx=(0 if not i else 5,0),ipady=6)
        a.metrics.append((b,name))
    actions=tk.Frame(parent,bg=BG)
    actions.pack(fill="x",pady=(12,0))
    btn(actions,"Importar vídeo",a.import_media).pack(side="left")
    btn(actions,"Abrir pasta de clips",lambda:open_folder(a)).pack(side="left",padx=6)
    a.dest=txt(actions,"",9,MUTED)
    a.dest.pack(side="right")
    paint(a)
    show_preview(a)


def open_folder(a):
    import os
    c=a.lib.settings()["Configurações"]
    p=c["backtrack"] or c["recordings"]
    if p and Path(p).is_dir():
        os.startfile(p)
    else:
        a.show("Configurações")


def send(a,command):
    a.commands.put(command)
    a.notice="Pedido enviado ao Aitum…"


def paint(a):
    if a.page!="Dashboard" or a.stop.is_set():
        return
    update_match(a)
    screen=a.screen
    w,h=screen.winfo_width(),screen.winfo_height()
    if w>10 and h>10:
        player=a.player
        text=player.status or (f"Até {player.rate} FPS" if player.rate else "")
        a.preview_info.configure(text=text[:31])
        if player.rate and player.ready and player.target:
            if player.rate==60:
                screen.delete("all")
            screen.after(300,lambda:paint(a))
            return
        screen.delete("all")
        if not player.mode or not player.guard.limit:
            screen.create_text(w//2,h//2,text="Pré-visualização desligada",font=("Segoe UI",14,"bold"),fill=FG)
        elif a.preview_frame and not player.ready and "sem sinal" not in a.status.lower():
            im=Image.open(io.BytesIO(a.preview_frame))
            im.thumbnail((w,h))
            screen.photo=ImageTk.PhotoImage(im)
            screen.create_image(w//2,h//2,image=screen.photo)
        else:
            x,y=w//2,h//2-20
            for sign in (-1,1):
                for up in (-1,1):
                    xx,yy=x+sign*44,y+up*30
                    screen.create_line(xx-sign*14,yy,xx,yy,xx,yy-up*13,fill=RED,width=3)
            screen.create_text(x,y,text="\ue714",font=("Segoe MDL2 Assets",25),fill=FG)
            screen.create_text(x,y+60,text="À espera do sinal do jogo" if "sem sinal" in a.status.lower() else "Sem imagem do jogo",font=("Segoe UI",14,"bold"),fill=FG)
    screen.after(350,lambda:paint(a))


def update_home(a,c):
    totals=dict(a.lib.rows("select type,count(*) from items group by type"))
    for (b,name),kind in zip(a.metrics,("MediaAsset","HighlightCandidate","PublishedPackage")):
        b.config(text=f"{totals.get(kind,0)}    {name}   ›")
    a.source_title.config(text=c["live_source"] or "Escolhe uma fonte")
    a.dest.config(text=f'{c["mode"]}    /    {c["canvas"][0]} × {c["canvas"][1]}   vertical')
    active="HUD horizontal ativo" in a.status
    for light,(ok,value) in zip(a.lights,[(bool(a.preview_frame),"Ligado" if a.preview_frame else "Verificar"),
                  (active,"Ativa" if active else "Em pausa"),(a.buffer,f'{c["buffer_seconds"]} s' if a.buffer else "Inativo")]):
        light.config(text="●  "+value,fg=GREEN if ok else GOLD)
    replay=c["capture_mode"]=="Backtrack"
    for button in a.mode_buttons:
        button.configure(state="disabled" if a.recording else "normal")
    a.record_btn.configure(text="Parar gravação" if a.recording else "Iniciar gravação",
        state="disabled" if (replay and not a.recording) or (a.recording and not a.owned) or a.recording is None else "normal")
    a.clip_btn.configure(text=f'Guardar últimos {c["buffer_seconds"]} s',state="normal" if replay and a.buffer and a.recording is False else "disabled")
    if a.notice:
        a.feedback.config(text=a.notice)
        if not a.feedback.winfo_manager():
            a.feedback.pack(before=a.feedback_anchor,fill="x",pady=(3,0))
    else:
        a.feedback.pack_forget()
    if a.player.streaming or a.player.recording or a.recording or a.player.guard.limit<60:
        a.dest.config(text="Novos trabalhos de edição em espera")
    a.hint.config(text=("Liga a consola ou o PC de jogo. A deteção retoma quando chegar imagem." if "sem sinal" in a.status.lower()
        else "Carrega na imagem para ampliar e verificar o HUD." if active else a.status))


SECTIONS={
 "Configurações":{
    "Jogo e OBS":"live_source source_confirmed mode buffer_seconds before_seconds after_seconds",
    "Pastas":"archive_root recordings backtrack scan_since free_gb stable_seconds budgets_gb",
    "Clips":"duration limit resolution fps encoder lead_fraction",
    "Avançado":"obs canvas sync_samples candidate_budget event_margins"},
 "IA":{
    "Deteção":"adaptive_hud ocr interval dedup_seconds analyse_voice speech",
    "Modelos locais":"backend multimodal llm vision_backend vision device fallback",
    "Pontuação":"visual_threshold weights",
    "Avançado":"context memory_mb timeout worker_python speech_dir mask_model cloud_text_url allow_cloud_text"},
 "Content DNA":{
    "Identidade":"brand logo languages hashtags style voice",
    "Imagem":"look zoom fill transition cover_time intro outro",
    "Legendas e som":"subtitles font color animation music sfx"}}

HELP={
 "live_source":"Escolhe a imagem completa do jogo, incluindo o contador de eliminações.",
 "source_confirmed":"Ativa a deteção automática depois de verificares a imagem.",
 "mode":"Em Resurgence, eliminar uma equipa vale menos na seleção de clips.",
 "buffer_seconds":"Indica a duração configurada no Aitum. Não altera o OBS.",
 "before_seconds":"Contexto a guardar antes da jogada, em segundos.",
 "after_seconds":"Espera antes de pedir o Backtrack para incluir a reação.",
 "archive_root":"Pasta principal com as gravações organizadas por dia.",
 "recordings":"Onde o Creator procura partidas completas.",
 "backtrack":"Onde procura os momentos guardados pelo Aitum.",
 "scan_since":"Deixa em branco para incluir todo o histórico. Dia/mês/ano e hora.",
 "free_gb":"Pausa o processamento quando o espaço livre for inferior a este valor.",
 "stable_seconds":"Tempo sem alterações antes de importar um ficheiro. Mínimo de 2 s.",
 "budgets_gb":"Limites para avisos de espaço. Nenhum ficheiro é apagado.",
 "duration":"Duração habitual de um clip editado.",
 "limit":"Quantos projetos preparar automaticamente por gravação.",
 "resolution":"Qualidade do vídeo exportado. Não altera a captura no OBS.",
 "fps":"Imagens por segundo na exportação. 60 dá maior fluidez.",
 "encoder":"Usa o processador ou a placa gráfica AMD para exportar.",
 "lead_fraction":"Percentagem do clip antes do momento principal.",
 "obs":"Endereço local da ligação ao OBS. Só muda se alteraste a porta.",
 "canvas":"Largura e altura da saída vertical do Aitum, em píxeis.",
 "sync_samples":"Medições em segundos, separadas por ponto e vírgula. Deixa vazio se desconhecidas.",
 "candidate_budget":"Máximo de sugestões por lote. As restantes ficam pendentes.",
 "event_margins":"Segundos antes e depois de cada jogada. Vazio usa a duração habitual.",
 "adaptive_hud":"Procura rapidamente avisos curtos quando muda a faixa de eliminações.",
 "ocr":"Idioma dos textos dentro do jogo. Vazio desliga a leitura.",
 "interval":"Segundos entre leituras gerais. Um valor menor aumenta o trabalho.",
 "dedup_seconds":"Agrupa avisos repetidos durante este intervalo.",
 "analyse_voice":"Usa a transcrição para procurar reações durante o jogo.",
 "speech":"Escolhe um modelo local de voz. Deixa vazio para não transcrever.",
 "backend":"Serviço instalado neste computador que executa os modelos.",
 "multimodal":"Modelo para rever imagens de jogadas. Vazio usa a alternativa visual.",
 "llm":"Modelo de escrita para sugerir títulos. É opcional.",
 "vision_backend":"Usa o serviço principal ou escolhe outro para imagens.",
 "vision":"Modelo opcional se não estiver definido um modelo de imagem e texto.",
 "device":"Escolhe o hardware preferido para os modelos compatíveis.",
 "fallback":"Permite continuar se um recurso opcional estiver indisponível.",
 "visual_threshold":"Pontuação mínima para uma sugestão visual. Não confirma eliminações.",
 "weights":"Pontuação por tipo de jogada. Limpa o valor para usar o perfil do jogo.",
 "context":"Quantidade de texto que o modelo consegue considerar. Mais exige memória.",
 "memory_mb":"Tamanho máximo do modelo. Zero deixa o tamanho sem limite.",
 "timeout":"Segundos a aguardar pela resposta do modelo.",
 "worker_python":"Executável do ambiente local de reconhecimento de voz.",
 "speech_dir":"Pasta do modelo de transcrição já instalado.",
 "mask_model":"Ficheiro de reconhecimento da pessoa para o enquadramento.",
 "cloud_text_url":"Endereço opcional do serviço de títulos. Exige HTTPS.",
 "allow_cloud_text":"Autoriza o envio da categoria do momento para criar títulos externos.",
 "brand":"Nome a apresentar nos teus vídeos.",
 "logo":"Escolhe uma imagem para a tua marca.",
 "languages":"Qual o idioma a usar primeiro nos textos.",
 "hashtags":"Escreve as etiquetas separadas por espaços. Exemplo: #Warzone #Gaming",
 "style":"Estilo pretendido para as sugestões. Usa auto para seleção automática.",
 "voice":"Descreve o tom dos títulos, por exemplo, descontraído ou competitivo.",
 "look":"Aspeto das cores na imagem final.",
 "zoom":"Ampliação do momento principal entre 1 e 3 vezes.",
 "fill":"A montagem vertical do Aitum mantém o enquadramento original. Esta opção só afeta outras edições.",
 "transition":"Efeito entre partes do vídeo.",
 "cover_time":"Posição da imagem de capa no vídeo, do início até ao fim.",
 "intro":"Vídeo opcional antes da jogada.",
 "outro":"Vídeo opcional depois da jogada.",
 "subtitles":"Mostra as falas quando existir uma transcrição.",
 "font":"Letra usada nos textos do clip.",
 "color":"Cor dos elementos da tua marca.",
 "animation":"Como o texto aparece no ecrã.",
 "music":"Escolhe um ficheiro de música que possas utilizar.",
 "sfx":"Escolhe um efeito sonoro local."}

TITLES=dict(scan_since="Importar a partir de", live_source="Fonte do jogo",source_confirmed="Imagem completa verificada",
 mode="Modo de jogo",buffer_seconds="Histórico do Backtrack (s)",archive_root="Arquivo diário",backtrack="Pasta dos Backtracks",
 stable_seconds="Tempo de espera (s)",lead_fraction="Antes da jogada (%)",event_margins="Duração por jogada",
 canvas="Tamanho vertical",sync_samples="Atraso do Aitum",obs="Endereço do OBS",adaptive_hud="Leitura rápida do jogo",
 ocr="Idioma do jogo",dedup_seconds="Agrupar repetições (s)",weights="Importância das jogadas",
 multimodal="Imagem e texto",vision="Modelo visual alternativo",context="Memória de contexto",
 hashtags="Etiquetas",zoom="Ampliação",intro="Vídeo de abertura",outro="Vídeo de fecho",
 cover_time="Posição da capa (%)",visual_threshold="Pontuação mínima (%)",interval="Leitura geral (s)",
 budget="Espaço",speech_dir="Modelo de voz",worker_python="Programa de transcrição",mask_model="Modelo de recorte",
 device="Processamento",memory_mb="Limite de memória (MiB)",timeout="Tempo de espera (s)",allow_cloud_text="Títulos online")
PERCENT={"cover_time","lead_fraction","visual_threshold"}
PATHS={"archive_root","recordings","backtrack","speech_dir","worker_python","mask_model","logo","music","sfx","intro","outro"}


def display(k,v):
    if k=="scan_since":
        return time.strftime("%d/%m/%Y %H:%M:%S",time.localtime(v)) if v else ""
    if k in PERCENT:
        return f"{v*100:g}"
    if k=="hashtags":
        return " ".join(v)
    if k=="sync_samples":
        return "; ".join(map(str,v))
    return str(v)


def parse(k,value,old):
    val=value.strip()
    if k=="scan_since":
        return int(time.mktime(time.strptime(val,"%d/%m/%Y %H:%M:%S"))) if val else 0
    if k in PERCENT:
        return float(val.replace(",","."))/100
    if k=="hashtags":
        return ["#"+tag.lstrip("#") for tag in val.replace(","," ").split()]
    if k=="sync_samples":
        return [float(s.strip().replace(",",".")) for s in val.split(";") if s.strip()]
    if type(old) is float:
        return float(val.replace(",","."))
    if type(old) is int:
        return int(val)
    return val


def field(parent,var):
    return tk.Entry(parent,textvariable=var,bg=BG,fg=FG,insertbackground=FG,relief="flat",
                    highlightthickness=1,highlightbackground=LINE,highlightcolor=RED,
                    font=("Segoe UI",10),width=12)


def grouped(a,p,k,v):
    from studio_ai import WEIGHTS
    keys=list(v) if k=="budgets_gb" else list(dict.fromkeys([*WEIGHTS,*v]))
    pairs=k=="event_margins"
    controls={}
    if pairs:
        txt(p,"Antes (s)",9,MUTED).grid(row=0,column=1)
        txt(p,"Depois (s)",9,MUTED).grid(row=0,column=2)
    for i,name in enumerate(keys,1):
        txt(p,WORDS.get(name,name),9,MUTED).grid(row=i,column=0,sticky="w",pady=2)
        controls[name]=[]
        for col,n in enumerate(v.get(name,["",""]) if pairs else [v.get(name,"")]):
            var=tk.StringVar(value=str(n))
            controls[name].append(var)
            field(p,var).grid(row=i,column=col+1,sticky="ew",padx=(8,0),ipady=3)
    def get():
        result={}
        for name,group in controls.items():
            raw=[var.get().strip() for var in group]
            if any(raw) or k=="budgets_gb":
                result[name]=[float(n.replace(",",".")) for n in raw] if pairs else int(raw[0])
        return result
    return get


def control(a,p,k,v,opts):
    if isinstance(v,dict):
        return grouped(a,p,k,v)
    if k=="canvas":
        dims=[tk.StringVar(value=str(x)) for x in v]
        field(p,dims[0]).pack(side="left",expand=True,fill="x",ipady=6)
        txt(p,"  ×  ").pack(side="left")
        field(p,dims[1]).pack(side="left",expand=True,fill="x",ipady=6)
        return lambda:[int(x.get()) for x in dims]
    if type(v) is bool:
        var=tk.BooleanVar(value=v)
        def paint_toggle():
            b.configure(text="●   Ativo" if var.get() else "○   Desligado",
                        fg=GREEN if var.get() else MUTED)
        def change():
            var.set(not var.get())
            paint_toggle()
        b=btn(p,"",change)
        b.pack(anchor="e")
        paint_toggle()
        return var.get
    choices={"languages":{"Português primeiro":["pt-PT","en"],"Inglês primeiro":["en","pt-PT"]},
        "device":{"Processador":"cpu","Placa gráfica":"gpu"},
        "encoder":{"Processador":"cpu","Placa AMD":"amf"},
        "mode":{"Resurgence":"Resurgence","Battle Royale":"Battle Royale"},
        "ocr":{"Inglês":"en-US","Português":"pt-PT","Desligado":""}}
    if k in opts or k in choices:
        mapping=choices.get(k) or {str(x):x for x in opts[k]}
        if v not in mapping.values():
            mapping[str(v)]=v
        var=tk.StringVar(value=next(s for s,x in mapping.items() if x==v))
        box=ttk.Combobox(p,textvariable=var,state="readonly",values=list(mapping),font=("Segoe UI",10))
        box.pack(fill="x")
        box.bind("<MouseWheel>",lambda e:"break")
        return lambda:mapping[var.get()]
    var=tk.StringVar(value=display(k,v))
    a.fields[k]=var
    if k in ("vision","multimodal","llm"):
        box=ttk.Combobox(p,textvariable=var,font=("Segoe UI",10))
        box.configure(postcommand=lambda:box.config(values=local_models(a)))
        btn(p,"Limpar",lambda:var.set("")).pack(side="right",padx=(6,0))
        box.pack(fill="x",expand=True)
        return var.get
    if k=="live_source":
        box=ttk.Combobox(p,textvariable=var,values=a.sources,font=("Segoe UI",10))
        box.configure(postcommand=lambda:box.config(values=a.sources))
        box.pack(fill="x")
        return var.get
    if k in PATHS:
        btn(p,"Escolher",lambda:a.folder(k)).pack(side="right",padx=(6,0))
    if k=="scan_since":
        btn(p,"Agora",lambda:var.set(display(k,time.time()))).pack(side="right",padx=(6,0))
    field(p,var).pack(fill="x",expand=True,ipady=6)
    return lambda:parse(k,var.get(),v)


def form(a,settings,opts,titles):
    titles.update(TITLES)
    a.fields={}
    a.getters={}
    a.titles=titles
    tabs=tk.Frame(a.content,bg=BG)
    tabs.pack(fill="x",pady=(0,12))
    foot=tk.Frame(a.content,bg=BG)
    foot.pack(side="bottom",fill="x",pady=(12,0))
    btn(foot,"Guardar alterações",a.save,True).pack(side="right")
    if a.page=="Configurações":
        for title,fn in [("Ver imagem",a.show_source),("Chave OBS",a.secret),("Iniciar com Windows",a.startup)]:
            btn(foot,title,fn).pack(side="left",padx=(0,6))
    if a.page=="IA":
        def check():
            from studio_ai import availability
            messagebox.showinfo("Serviços locais","\n".join(f"{k} · {v}" for k,v in availability().items()))
        btn(foot,"Testar serviços locais",check).pack(side="left")
    canvas=a.options=tk.Canvas(a.content,bg=BG,highlightthickness=0)
    sb=ttk.Scrollbar(a.content,command=canvas.yview)
    canvas.config(yscrollcommand=sb.set)
    sb.pack(side="right",fill="y")
    canvas.pack(fill="both",expand=True)
    panes={}
    def tab(name):
        for key,(pane,b) in panes.items():
            b.configure(fg=FG if name==key else MUTED,relief="flat")
        canvas.delete("all")
        pane=panes[name][0]
        canvas.create_window(0,0,window=pane,anchor="nw",width=max(1,canvas.winfo_width()),tags="body")
        canvas.yview_moveto(0)
        canvas.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))
        for key,(_,b) in panes.items():
            b.configure(text=("●  " if key==name else "")+key)
    def resize(e):
        canvas.itemconfigure("body",width=e.width)
        canvas.configure(scrollregion=canvas.bbox("all"))
    canvas.bind("<Configure>",resize)
    for name,keys in SECTIONS[a.page].items():
        b=btn(tabs,name,lambda n=name:tab(n))
        b.pack(side="left",padx=(0,6))
        body=tk.Frame(canvas,bg=BG)
        panes[name]=(body,b)
        body.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        for k in keys.split():
            row=tk.Frame(body,bg=PANEL,padx=16,pady=11)
            row.pack(fill="x",pady=(0,4))
            row.columnconfigure(0,weight=11,uniform="form")
            row.columnconfigure(1,weight=10,uniform="form")
            left=tk.Frame(row,bg=PANEL)
            left.grid(row=0,column=0,sticky="new",padx=(0,12))
            txt(left,titles[k],11,FG,True).pack(fill="x")
            hint=txt(left,HELP[k],9,MUTED,wraplength=330)
            hint.pack(fill="x")
            left.bind("<Configure>",lambda e,h=hint:h.configure(wraplength=max(180,e.width-10)))
            right=tk.Frame(row,bg=PANEL)
            right.grid(row=0,column=1,sticky="ew")
            a.getters[k]=control(a,right,k,settings[k],opts)
    tab(next(iter(panes)))


def save(a):
    values={}
    for k,get in a.getters.items():
        try:
            values[k]=get()
        except (ValueError,TypeError):
            messagebox.showwarning("Verifica a definição",a.titles[k]+"\n"+HELP[k])
            return
    if a.page=="Configurações":
        values["capture_mode"]=a.lib.settings()[a.page]["capture_mode"]
        if values["canvas"][0]>=values["canvas"][1]:
            messagebox.showwarning("Formato vertical","A altura deve ser superior à largura.")
            return
        if values["before_seconds"]+values["after_seconds"]>values["buffer_seconds"]:
            messagebox.showwarning("Backtrack demasiado curto","Reduz os segundos antes ou depois da jogada.")
            return
    try:
        a.lib.configure(a.page,values)
    except ValueError as exc:
        messagebox.showwarning("Não foi possível guardar",str(exc))
        return
    a.runtime()
    a.lib.log("Definições guardadas · "+a.page)
    a.dirty_check=False
    a.notice="Definições guardadas."
    a.show("Dashboard")


def describe(obj,kind):
    if "audio" in obj and "duration" in obj and "path" in obj:
        tracks = ("Mistura · Microfone · Jogo" if obj["audio"]==3 else
                  "1 pista de áudio" if obj["audio"]==1 else f'{obj["audio"]} pistas de áudio')
        return f'{clock(obj["duration"])}   ·   {tracks}'
    if kind=="CandidateQueue":
        return f'{WORDS.get(obj["status"],obj["status"])}  ·  {obj["candidate"]["score"]} pontos'
    if kind=="HudState":
        return obj["state"]
    if kind=="MatchSession":
        return f'{clock(obj["start"])} – {clock(obj["end"])}'
    if kind=="CombatEvent":
        return f'{clock(obj["at"])}   {WORDS.get(obj["kind"],obj["kind"])}   ·   {WORDS.get(obj["review"],obj["review"])}'
    if "events" in obj:
        return f'{clock(obj["start"])} – {clock(obj["end"])}   ·   {obj["score"]} pontos'
    if kind=="LiveCandidate":
        return WORDS.get(obj["kind"],obj["kind"])+" · "+obj["status"]
    if "platforms" in obj:
        return " · ".join(obj["platforms"])
    return Path(obj.get("path","")).name or obj.get("reason",kind)


def clock(seconds):
    return f"{int(seconds)//60:02}:{int(seconds)%60:02}"


EMPTY={
 "Gravações":("Ainda não há gravações","Importa um vídeo ou inicia uma gravação a partir do ecrã inicial."),
 "Partidas":("Ainda não há partidas","As partidas aparecem aqui depois de uma análise do jogo."),
 "Eventos detetados":("Ainda não há eventos","Quando o Creator reconhecer uma jogada, poderás confirmá-la ou rejeitá-la aqui."),
 "Clips candidatos":("Ainda não há sugestões","Importa uma gravação horizontal do jogo. Depois da análise, escolhe aqui os momentos a editar."),
 "Editor":("Ainda não há projetos","Abre uma gravação ou uma sugestão no editor para começar."),
 "Conteúdos prontos":("Ainda não há clips prontos","Os vídeos exportados vão aparecer aqui para revisão."),
 "Publicação":("Não há clips para aprovar","Depois de exportar, podes aprovar cada clip. A publicação é manual."),
 "Fila de processamento":("Tudo em dia","Quando importares ou exportares um vídeo, podes acompanhar o progresso aqui.")
}


def empty_view(a):
    title,tip=EMPTY.get(a.page,("Sem elementos","Os resultados vão aparecer aqui."))
    panel=tk.Frame(a.tree,bg=PANEL)
    txt(panel,title,16,FG,True).pack(anchor="center")
    txt(panel,tip,11,MUTED,wraplength=460).pack(anchor="center",pady=12)
    if a.page in ("Clips candidatos","Gravações","Biblioteca","Eventos detetados","Partidas"):
        btn(panel,"Importar vídeo",a.import_media,True).pack()
    elif a.page in ("Editor","Conteúdos prontos","Publicação"):
        btn(panel,"Ver gravações",lambda:a.show("Gravações"),True).pack()
    return panel


def local_models(a):
    import httpx
    backend=a.getters["backend"]()
    port,path={"ollama":(11434,"api/tags"),"llama.cpp":(8080,"v1/models"),
               "lmstudio":(1234,"v1/models")}[backend]
    try:
        data=httpx.get(f"http://127.0.0.1:{port}/{path}",trust_env=False,timeout=0.7).json()
        return [r.get("name") or r["id"] for r in data.get("models",data.get("data",[]))
                if not r.get("remote_host") and not r.get("remote_model")]
    except Exception:
        return []

