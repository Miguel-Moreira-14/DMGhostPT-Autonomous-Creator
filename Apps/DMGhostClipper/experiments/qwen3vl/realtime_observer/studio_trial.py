"""Ensaio isolado de uma gravação terminada, sem ligação ao OBS."""

import argparse, csv, json, math, time
from pathlib import Path
from studio_core import Library, atomic, digest, dump, probe
from studio_ai import WEIGHTS, deduplicate
from studio_pipeline import Pipeline
from studio_bench import compare, creator_results


def prepare(video, folder, encoder="cpu", length=30):
    video = video.resolve(strict=True)
    before = video.stat()
    w, h, d, a = probe(video)
    if not math.isfinite(d) or d <= 0:
        raise ValueError("Duração inválida")
    asset = digest(video)
    now = video.stat()
    if (before.st_size, before.st_mtime_ns) != (now.st_size, now.st_mtime_ns):
        raise ValueError("A gravação ainda está a mudar")
    folder.mkdir(parents=True, exist_ok=False)
    atomic(
        folder / "ensaio.json",
        dump(
            dict(
                sha256=asset,
                duration=d,
                width=w,
                height=h,
                audio=a,
                encoder=encoder,
                length=length,
            )
        ),
    )
    (folder / "marcas.csv").write_text("tempo;tipo;destaque\n", encoding="utf-8-sig")
    labels = [
        "Vitória",
        "Equipa eliminada",
        "Baixa tripla",
        "Baixa dupla",
        "Quatro eliminações",
        "Eliminações em série",
        "Inimigo morto",
        "Eliminação",
        "Humor",
        "Surpresa",
        "Jogada épica",
        "Combate",
    ]
    choices = "".join(
        f'<option value="{k}">{label}</option>'
        for k, label in zip(WEIGHTS, labels, strict=True)
    )
    atomic(
        folder / "marcar.html",
        Path(__file__)
        .with_name("trial_marks.html")
        .read_text("utf8")
        .replace("__EVENTS__", choices),
    )
    print(f"{w}×{h} · {d:.2f} s · {a} áudio · {asset[:12]}")
    print("Tipos:", ", ".join(WEIGHTS))


def annotation(path, meta, empty=False):
    events = []
    highlights = set()
    with path.open(encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src, delimiter=";")
        if reader.fieldnames != ["tempo", "tipo", "destaque"]:
            raise ValueError("Cabeçalho CSV inválido")
        for r in reader:
            parts = r["tempo"].strip().replace(",", ".").split(":")
            if len(parts) > 3 or any(not v.isdigit() for v in parts[:-1]):
                raise ValueError("Tempo inválido")
            values = list(map(float, parts))
            if any(not 0 <= x < 60 for x in values[1:]):
                raise ValueError("Minutos ou segundos inválidos")
            t = sum(x * 60**i for i, x in enumerate(reversed(values)))
            kind = r["tipo"].strip()
            flag = r["destaque"].strip()
            e = dict(at=t, kind=kind)
            if (
                None in r
                or kind not in WEIGHTS
                or flag not in ("0", "1")
                or not 0 <= t < meta["duration"]
                or e in events
            ):
                raise ValueError(
                    f"Marca inválida ou repetida na linha {reader.line_num}"
                )
            events.append(e)
            if flag == "1":
                highlights.add(t)
    if not events and not empty:
        raise ValueError(
            "Faltam marcas. Para uma partida sem eventos usa --sem-eventos."
        )
    if events and empty:
        raise ValueError("Há eventos na referência")
    return dict(meta, annotated=True, events=events, highlights=sorted(highlights))


def analyse(video, folder):
    import msvcrt

    with (folder / "ensaio.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        return run_analysis(video, folder)


def run_analysis(video, folder):
    video = video.resolve(strict=True)
    meta = json.loads((folder / "ensaio.json").read_bytes())
    asset = meta["sha256"]
    if digest(video) != asset:
        raise ValueError("O original mudou")
    l = Library(folder / "teste")
    try:
        l.configure(
            "Configurações",
            dict(
                l.settings()["Configurações"],
                archive_root="",
                duration=meta["length"],
                encoder=meta["encoder"],
                resolution="1080p",
            ),
        )
        l.configure(
            "IA",
            dict(
                l.settings()["IA"],
                fallback=False,
                allow_cloud_text=False,
                cloud_text_url="",
                vision="",
                multimodal="",
                speech="",
                llm="",
            ),
        )
        l.recover()
        s = video.stat()
        l.enqueue("source", "import", [str(video), s.st_mtime_ns, s.st_size])
        # The annotated trial measures all event classes, including non-combat highlights.
        p = Pipeline(l,combat_only=False)
        start = time.monotonic()
        from studio_matches import manual, decide
        # The explicit CLI analysis command is the trial operator's confirmation.
        while True:
            if l.rows("select 1 from items where type='MediaAsset' and id=?",asset):
                req=manual(l,asset)
                if req["state"]=="later":
                    decide(l,req["id"],"queued",meta["length"])
            if not l.step(p.handlers):
                break
            print(
                [
                    tuple(r)
                    for r in l.rows(
                        "select kind,status,count(*) from jobs group by kind,status"
                    )
                ],
                flush=True,
            )
        remaining = l.rows("select kind,status,error from jobs where status!='done'")
        if remaining:
            raise RuntimeError(
                "Verificar espaço, espera ou falha: "
                + str([tuple(x) for x in remaining])
            )
        if digest(video) != asset:
            raise ValueError("O original mudou durante o ensaio")
        data = creator_results(l.home / "data/library.db", asset)
        qc = [
            json.loads(r[0])["qc"]
            for r in l.rows("select payload from items where type='PublishedPackage'")
        ]
        if len(qc) != len(data["candidates"]):
            raise RuntimeError("Faltam variantes")
        report = dict(
            original_intacto=True,
            events=len(data["events"]),
            candidates=len(data["candidates"]),
            exports=qc,
            elapsed_last_run=round(time.monotonic() - start, 2),
        )
        atomic(folder / "resultado.json", dump(report))
        return report
    finally:
        l.db.close()


def evaluate(folder, empty=False, csv_path=None):
    meta = json.loads((folder / "ensaio.json").read_bytes())
    ref = annotation(csv_path or folder / "marcas.csv", meta, empty)
    data = creator_results(folder / "teste/data/library.db", ref["sha256"])
    scores = compare(ref, "creator", data)
    scores["events_raw"] = scores["events"]
    clean = deduplicate(data["events"])
    scores["events"] = compare(ref, "creator", dict(data, events=clean))["events"]
    scores["dedup_seconds"] = 3
    scores["timeline"] = [dict(at=e["at"], kind=e["kind"]) for e in clean]
    atomic(folder / "referencia.json", dump(ref))
    atomic(folder / "metricas.json", dump(scores))
    return scores


def guided(base=Path("D:/CreatorEnsaios")):
    import os, tkinter as tk
    from tkinter import filedialog, messagebox
    from datetime import datetime

    root = tk.Tk()
    root.withdraw()
    try:
        name = filedialog.askopenfilename(
            title="Escolhe a partida terminada",
            initialdir="D:/OBS",
            filetypes=[("Gravações", "*.mp4 *.mkv *.mov *.ts")],
        )
        if not name:
            return
        video = Path(name)
        folder = base / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        print("Pasta do ensaio", folder, flush=True)
        prepare(video, folder, "amf", 30)
        os.startfile(folder / "marcar.html")
        if not messagebox.askokcancel(
            "DMGhostPT",
            "Marca os eventos na página local e guarda o CSV. Quando terminares, carrega em OK para escolher o CSV e iniciar a análise.",
        ):
            return
        csv_name = filedialog.askopenfilename(
            title="Escolhe o CSV desta partida", filetypes=[("Marcas", "*.csv")]
        )
        if not csv_name:
            return
        csv_path = Path(csv_name)
        meta = json.loads((folder / "ensaio.json").read_bytes())
        empty = (
            messagebox.askyesno(
                "DMGhostPT", "A partida foi revista e não contém nenhum evento?"
            )
            if len(csv_path.read_text("utf-8-sig").strip().splitlines()) == 1
            else False
        )
        annotation(csv_path, meta, empty)
        atomic(folder / "marcas.csv", csv_path.read_text(encoding="utf-8-sig"))
        report = analyse(video, folder)
        scores = evaluate(folder, empty)
        print(dump(scores))
        os.startfile(folder)
        summary = scores["highlights"]
        messagebox.showinfo(
            "DMGhostPT",
            f'{report["candidates"]} candidatos e {len(report["exports"])} vídeos. Destaques encontrados {summary["tp"]}, em falta {summary["fn"]}, falsos positivos {summary["fp"]}.',
        )
    finally:
        root.destroy()


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["assistido"]:
        guided()
        raise SystemExit(0)
    p = argparse.ArgumentParser()
    p.add_argument("acao", choices=["preparar", "analisar", "medir"])
    p.add_argument("pasta", type=Path)
    p.add_argument("--csv", type=Path)
    p.add_argument("--video", type=Path)
    p.add_argument("--encoder", choices=["amf", "cpu"], default="cpu")
    p.add_argument("--duracao", choices=[15, 30, 60, 90], type=int, default=30)
    p.add_argument("--sem-eventos", action="store_true")
    a = p.parse_args()
    if a.acao != "medir" and not a.video:
        p.error("Indica o original com --video")
    if a.acao == "preparar":
        prepare(a.video, a.pasta, a.encoder, a.duracao)
    elif a.acao == "analisar":
        print(dump(analyse(a.video, a.pasta)))
    else:
        print(dump(evaluate(a.pasta, a.sem_eventos, a.csv)))
