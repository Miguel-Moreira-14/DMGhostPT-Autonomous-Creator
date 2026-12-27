"""Local match selection and supervised, reversible editing preferences."""
from pathlib import Path
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from statistics import median
from tkinter import messagebox, simpledialog
from PIL import Image, ImageChops, ImageStat
import auto_highlights as ah
from clip_render import probe, Cut, Project, media, VIDEO

import os
DB = Path(os.getenv("DMG_HOME",Path(__file__).resolve().parents[3])) / "data/library.db"
NAMES = dict(victory="Vitória", squad_wipe="Equipa eliminada", triple_kill="Tripla",
             double_kill="Dupla", elimination="Eliminação", headshot="Headshot",
             intense_combat="Combate", other="Outro")


def identity(path):
    path = Path(path)
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for pos in sorted({0,stat.st_size//2,max(0,stat.st_size-65536)}):
            stream.seek(pos)
            digest.update(stream.read(65536))
    return [stat.st_size, stat.st_mtime_ns, digest.hexdigest()]


def scan(job, path, region, progress):
    path = Path(media(path, VIDEO))
    stamp = identity(path)
    w,h,duration,tracks = probe(path)
    if duration < 2:
        raise ValueError("Escolhe uma partida com pelo menos dois segundos.")
    if w >= h:
        region = "landscape"
    try:
        model = ah.check_model(ah.MODEL, 8)
    except Exception:
        model = None
    samples = []
    failed = sheets = 0

    def check():
        if job.cancelled.is_set():
            raise InterruptedError("Análise cancelada. A montagem foi preservada.")

    ocr = ah.WindowsOCR()
    try:
        for offset in range(0, int(duration+.999), 48):
            check()
            span = min(48, duration-offset)
            if span < .25:
                break
            with tempfile.TemporaryDirectory(prefix="DMG-match-") as tmp:
                folder = Path(tmp)
                job.run(["ffmpeg","-v","error","-nostdin","-protocol_whitelist","file,pipe",
                         "-ss",str(offset),"-t",str(span),"-i",str(path),"-an",
                         "-vf",ah.build_video_filter(.5,region),"-q:v","3","%05d.jpg"],folder)
                images = sorted(folder.glob("*.jpg"))
                if not images:
                    raise ValueError("Sem imagem na partida aos %d s." % offset)
                frames = []
                best = {}
                last = None
                for i,img in enumerate(images):
                    check()
                    t = min(duration-.01,offset+i*.5+.25)
                    if i%6 == 0:
                        progress(f"HUD · {t/duration:.0%} · " + (model or "Qwen indisponível"))
                    text = ocr.recognize(img)
                    with Image.open(img) as im:
                        grey = im.convert("L").resize((64,36))
                    motion = ImageStat.Stat(ImageChops.difference(grey,last)).mean[0] if last else 0
                    last = grey
                    if ah.is_menu_or_map_screen(text):
                        continue
                    frame = ah.Frame(f"F{offset*2+i+1:04d}",t,img,text)
                    frames.append(frame)
                    rank = (bool(ah.detect_hud_signals(text)),min(motion,35))
                    slot = i//12
                    if slot not in best or rank > best[slot][0]:
                        best[slot] = rank,frame
                picks,_ = ah.build_hud_picks(frames,path,duration,6,4,bool(tracks),3)
                for pick in picks:
                    samples.append([pick.seconds,pick.category,pick.score,"HUD"])
                if model and best:
                    chosen = [f for _,f in best.values()]
                    for sheet,group in ah.make_sheets(chosen,folder/"sheets",region):
                        check()
                        sheets += 1
                        progress(f"Qwen · bloco {offset//48+1} · folha {sheets}")
                        try:
                            result = ah.ask_qwen(model,sheet,group,90)
                            picks = ah.validate(result,group,path,duration,6,4,3,bool(tracks))
                        except Exception:
                            failed += 1
                            continue
                        for pick in picks:
                            if pick.category in NAMES:
                                samples.append([pick.seconds,pick.category,pick.score,"Qwen"])
    finally:
        ocr.close()
    check()
    if identity(path) != stamp:
        raise ValueError("A gravação mudou durante a análise.")
    status = f"HUD + Qwen · {sheets-failed}/{sheets} folhas lidas" if sheets else "Só HUD · sem análise Qwen"
    if not samples:
        raise ValueError(status+" · Sem destaques suficientes. Mantive a montagem.")
    return dict(path=str(path), region=region, stamp=stamp, duration=duration, samples=sorted(samples), status=status)


def preferences(db=DB):
    if not db.exists():
        return {}
    votes = {}
    with closing(sqlite3.connect(db)) as conn:
        for (payload,) in conn.execute("SELECT payload FROM reviews ORDER BY rowid DESC LIMIT 100"):
            for kind,keep,lead,tail in json.loads(payload):
                votes.setdefault(kind,[]).append((keep,lead,tail))
    return votes


def save_review(data, votes, db=DB):
    # Replacing a review for the same recording prevents repeated training votes.
    key = data["stamp"][2]
    db.parent.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS reviews(source TEXT PRIMARY KEY,payload TEXT NOT NULL)")
        conn.execute("INSERT OR REPLACE INTO reviews VALUES(?,?)",(key,json.dumps(votes)))


def plan(data, limit, profile):
    groups = []
    for t,kind,score,engine in data["samples"]:
        if kind not in NAMES:
            continue
        votes = profile.get(kind,[])
        good = [row for row in votes if row[0]]
        bias = (2*len(good)-len(votes))/(2+len(votes))
        rank = ah.CATEGORIES[kind]+6*(score-3)+65*bias
        if bias <= -.5 or rank < 25:
            continue
        def margin(col,default):
            values = [r[col] for r in good if r[col] is not None]
            return median(values) if values else default
        a,b = max(0,t-margin(1,6)),min(data["duration"],t+margin(2,4))
        if b-a < .2:
            continue
        groups.append([a,b,rank,kind,t,t])
    merged = []
    for g in sorted(groups):
        if merged and g[0] <= merged[-1][1]+.3:
            prev = merged[-1]
            prev[1] = max(prev[1],g[1])
            prev[4] = min(prev[4],g[4])
            prev[5] = max(prev[5],g[5])
            if g[2] > prev[2]:
                prev[2:4] = g[2:4]
        else:
            merged.append(g)
    return sorted(sorted(merged,key=lambda g:-g[2])[:limit])


def compare(data,cuts):
    src = data["path"]
    if identity(media(src,VIDEO)) != data["stamp"]:
        raise ValueError("A partida original mudou. Volta a analisar.")
    spans = sorted((c.start,c.end) for c in cuts if Path(c.path)==Path(src))
    if cuts and not spans:
        raise ValueError("A montagem já não contém a partida analisada.")
    kept = removed = changed = added = 0
    votes = []
    lines = []
    for a,b,_,kind,first,last in data["proposal"]:
        matches = [(x,y) for x,y in spans if min(y,b)-max(x,a) >= .1]
        lead = tail = None
        if matches:
            kept += 1
            x,y = max(a-10,matches[0][0]),min(b+10,max(y for _,y in matches))
            if x <= first and last <= y:
                lead,tail = min(16,first-x),min(14,y-last)
            edited = abs(x-a)+abs(y-b)>.05 or sum(min(v,b)-max(u,a) for u,v in matches)<b-a-.05
            changed += int(edited)
            action = f"{x:.1f}–{y:.1f}s" if edited else "mantido"
        else:
            removed += 1
            action = "retirado"
        votes.append([kind,bool(matches),lead,tail])
        lines.append(f"{NAMES[kind]}  {a:.1f}–{b:.1f}s  →  {action}")
    for x,y in spans:
        extra = [(ah.CATEGORIES[k],t,k) for t,k,_,_ in data["samples"]
                 if x<=t<=y and k in NAMES and not any(a<=t<=b for a,b,*_ in data["proposal"])]
        if extra:
            _,t,k = max(extra)
            votes.append([k,True,min(16,t-x),min(14,y-t)])
            added += 1
            lines.append(f"+ {NAMES[k]} aos {t:.1f}s")
    return votes, f"Mantidos {kept} · Ajustados {changed} · Retirados {removed} · Adicionados {added}", lines


class Highlights:
    def highlights_ai(self):
        if not self.apply():
            return
        if not self.cut:
            self.import_files()
            if not self.cut:
                return
        if len(self.project.cuts)>1 or self.project.layers or self.project.highlights or self.cut!=Cut(self.cut.path,probe(self.cut.path)[2],track=self.cut.track):
            if not messagebox.askokcancel("Montagem IA",
                    "Analisar o ficheiro completo do trecho selecionado e substituir a sequência e camadas por novos cortes? Podes desfazer.",parent=self):
                return
        path = self.cut.path
        w,h,*_ = probe(path)
        region = "full"
        if h>w:
            answer = messagebox.askyesnocancel("Enquadramento",
                    "O jogo ocupa apenas a metade inferior?\nSim para gameplay em baixo. Não para imagem inteira.",parent=self)
            if answer is None:
                return
            if answer:
                region = "bottom-half"
        limit = simpledialog.askinteger("Montagem IA","Máximo de destaques a manter (1–50)",initialvalue=10,
                                        minvalue=1,maxvalue=50,parent=self)
        if not limit:
            return
        original = self.project.dumps()
        track = self.cut.track
        def analyse(job):
            data = scan(job,path,region,lambda msg:self.send(("analysis",job,msg)))
            data["proposal"] = plan(data,limit,preferences())
            if not data["proposal"]:
                raise ValueError("Sem destaques compatíveis com as preferências atuais.")
            return data
        def ready(data):
            if self.project.dumps()!=original or self.snapshot()!=self.last_form:
                return self.note("A montagem mudou. Repete a análise.")
            segments = data["proposal"]
            rows = [f"{a:.1f}–{b:.1f}s   {NAMES[k]}" for a,b,_,k,*_ in segments]
            total = sum(g[1]-g[0] for g in segments)
            if not messagebox.askokcancel("Rever proposta",
                    f"{data['status']}\n{len(rows)} destaques · {total:.1f}s\n\n"+
                    "\n".join(rows[:10])+("\n…" if len(rows)>10 else "")+
                    "\n\nAplicar na sequência para editar?",parent=self):
                return self.note("Montagem preservada.")
            cuts = [Cut(path,end=b,start=a,track=track) for a,b,*_ in segments]
            self.record()
            self.project.cuts = cuts
            self.project.highlights = data
            self.project.layers = []
            self.layer_index = None
            self.index = self.position = 0
            self.tab = "CORTE"
            self.refresh()
            self.note(data["status"]+" · Revê os cortes e usa Aprender edição quando terminares.")
        self.work("A analisar a partida…",analyse,ready)

    def learn_edit(self):
        if not self.apply():
            return
        data = self.project.highlights
        if not data:
            return self.note("Usa Montagem IA antes de ensinar os teus cortes.")
        original = self.project.dumps()
        cuts = list(self.project.cuts)

        def review(job):
            updated,status = recheck(job,data,cuts,lambda msg:self.send(("analysis",job,msg)))
            if job.cancelled.is_set():
                raise InterruptedError("Cancelado.")
            return status,compare(updated,cuts)

        def confirm(result):
            if self.project.dumps()!=original or (self.cut and self.snapshot()!=self.last_form):
                return self.note("A montagem mudou. Repete a revisão.")
            status,(votes,summary,lines) = result
            prompt = (status+"\n"+summary+"\n\n"+"\n".join(lines[:10])+
                      ("\n…" if len(lines)>10 else "")+
                      "\n\nAprender tipos de momento e tempo antes/depois? Substitui a avaliação anterior desta partida. Não aprende efeitos nem ordem.")
            if not messagebox.askyesno("Aprender edição",prompt,parent=self):
                return self.note("Preferências preservadas.")
            try:
                save_review(data,votes)
                self.note("Preferências locais atualizadas · "+summary)
            except Exception as exc:
                self.note(f"Não foi possível aprender · {exc}")
        self.work("A comparar a edição…",review,confirm)


def recheck(job, data, cuts, progress):
    """Review changed source footage only. The original proposal stays immutable."""
    original = [(a,b) for a,b,*_ in data["proposal"]]
    current = [(c.start,c.end) for c in cuts if Path(c.path)==Path(data["path"])]
    changed = sorted(set(original).symmetric_difference(current))
    if not changed:
        return data, "Mesmos intervalos · análise original"
    path = media(data["path"],VIDEO)
    if identity(path)!=data["stamp"]:
        raise ValueError("A partida original mudou.")
    try:
        model = ah.check_model(ah.MODEL,8)
    except Exception:
        return data, "Qwen indisponível · comparação com análise guardada"
    w,h,_,_ = probe(path)
    region = data.get("region", "landscape" if w>=h else "full")
    samples = list(data["samples"])
    success = 0
    details = []
    for i,(a,b) in enumerate(changed):
        if job.cancelled.is_set():
            raise InterruptedError("Revisão cancelada.")
        progress(f"Qwen · a rever alteração {i+1}/{len(changed)}")
        with tempfile.TemporaryDirectory(prefix="DMG-review-") as tmp:
            folder = Path(tmp)
            frames = []
            for n,f in enumerate((.15,.42,.65,.87)):
                t = a+(b-a)*f
                img = folder/f"{n}.jpg"
                job.run(["ffmpeg","-v","error","-nostdin","-protocol_whitelist","file,pipe",
                         "-ss",str(t),"-i",path,"-frames:v","1","-vf",
                         ah.build_video_filter(1,region).split(",",1)[1],str(img)],folder)
                if img.exists():
                    frames.append(ah.Frame(f"F{n+1:04d}",t,img))
            if not frames:
                continue
            sheet,group = ah.make_sheets(frames,folder/"review",region)[0]
            try:
                result = ah.ask_qwen(model,sheet,group,90)
                extra = ah.validate(result,group,Path(path),data["duration"],6,4,3,False)
            except Exception:
                continue
            success += 1
            if extra:
                details.append(f"{a:.1f}s " + ", ".join(NAMES[p.category] for p in extra if p.category in NAMES))
            if (a,b) in current:
                samples.extend([p.seconds,p.category,p.score,"Qwen"] for p in extra if p.category in NAMES)
    return dict(data,samples=samples), f"Qwen · {success}/{len(changed)} alterações revistas\n" + " · ".join(details[:3])


