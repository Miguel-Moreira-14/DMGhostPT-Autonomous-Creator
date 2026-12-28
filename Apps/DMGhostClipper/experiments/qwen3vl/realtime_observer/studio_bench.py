"""Comparação local de resultados de um único VOD, sem importar caminhos externos."""

import json, math, re, argparse
from pathlib import Path
from studio_core import digest


def windows(engine, data, duration):
    if engine == "clipper" and (data.get("files", 1) != 1 or data.get("errors")):
        raise ValueError("É necessário um único vídeo sem erros")
    for x in data[
        {"clipper": "clips", "auto": "moments", "creator": "candidates"}[engine]
    ]:
        a, b = x["start"], x["end"]
        if not (0 <= a < b <= duration):
            raise ValueError("Intervalo inválido")
        if x.get("keep", True) and x.get("selected", True):
            yield a, b


def score(points, spans):
    # Atribuir primeiro o intervalo elegível com o fim mais próximo.
    left = sorted(spans, key=lambda x: x[1])
    tp = 0
    for t in sorted(points):
        for i, (a, b) in enumerate(left):
            if a <= t <= b:
                tp += 1
                left.pop(i)
                break
    return dict(
        tp=tp,
        fp=len(left),
        fn=len(points) - tp,
        precision=tp / len(spans) if spans else None,
        recall=tp / len(points) if points else None,
    )


def wer(ref, hyp):
    def tokens(s):
        return re.findall(r"\w+", s.casefold())

    a, b = tokens(ref), tokens(hyp)
    if not a:
        return None
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1] + 1, d[j] + 1, d[j - 1] + (x != y)))
        d = row
    return d[-1] / len(a)


def compare(ref, engine, data):
    duration = ref["duration"]
    if not math.isfinite(duration) or duration <= 0 or not ref.get("annotated"):
        raise ValueError("Falta referência manual")

    def points(obj, k):
        ts = [x["at"] for x in obj["events"] if x["kind"] == k]
        if any(not 0 <= t <= duration for t in ts):
            raise ValueError("Tempo inválido")
        return ts

    out = {}
    if "highlights" in ref:
        ts = ref["highlights"]
        if any(not 0 <= t <= duration for t in ts):
            raise ValueError("Tempo inválido")
        spans = list(windows(engine, data, duration))
        out["highlights"] = score(ts, spans)
        out["selected_seconds"] = sum(b - a for a, b in spans)
    if "events" in ref and "events" in data:
        kinds = {e["kind"] for o in (ref, data) for e in o["events"]}
        out["events"] = {
            k: score(points(ref, k), [(t - 1, t + 1) for t in points(data, k)])
            for k in sorted(kinds)
        }
    if "text" in ref and "text" in data:
        out["wer"] = wer(ref["text"], data["text"])
    if not out:
        raise ValueError("Sem métricas comparáveis")
    return out


def creator_results(db, asset):
    import sqlite3

    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if not conn.execute(
            "select 1 from jobs where id=? and status='done'", (asset,)
        ).fetchone():
            raise ValueError("Análise não concluída")

        def read(kind):
            return [
                json.loads(r[0])
                for r in conn.execute(
                    "select payload from items where type=? and asset=?", (kind, asset)
                )
            ]

        return dict(
            sha256=asset,
            events=read("CombatEvent"),
            candidates=read("HighlightCandidate"),
        )
    finally:
        conn.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("video", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("results", nargs="+", help="motor=ficheiro.json")
    args = p.parse_args()
    ref = json.loads(args.reference.read_bytes())
    if digest(args.video) != ref["sha256"]:
        raise ValueError("Original diferente")
    for pair in args.results:
        engine, path = pair.split("=", 1)
        data = (
            creator_results(Path(path), ref["sha256"])
            if engine == "creator" and path.endswith(".db")
            else json.loads(Path(path).read_bytes())
        )
        if data.get("sha256", ref["sha256"]) != ref["sha256"]:
            raise ValueError("Resultado diferente")
        print(engine, json.dumps(compare(ref, engine, data), allow_nan=False))
