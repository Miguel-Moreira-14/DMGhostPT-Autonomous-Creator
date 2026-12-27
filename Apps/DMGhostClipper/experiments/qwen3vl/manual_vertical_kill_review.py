from __future__ import annotations

import argparse
import html
import json
import math
import os
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import quote


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def build_review_windows(
    report: dict[str, Any],
    group_gap_seconds: float = 1.0,
    before_seconds: float = 2.5,
    after_seconds: float = 3.5,
    evidence_padding_seconds: float = 2.0,
) -> list[dict[str, Any]]:
    """Build human-review windows from explicit ENEMY KILLED text readings only.

    Nearby image readings are clustered for review convenience. This is not
    an event count and does not confirm that readings refer to the same kill.
    """
    if group_gap_seconds < 0 or before_seconds < 0 or after_seconds < 0:
        raise ValueError("Os intervalos não podem ser negativos.")
    if evidence_padding_seconds < 0:
        raise ValueError("A margem de evidência não pode ser negativa.")

    frames = report.get("frame_classifications")
    if not isinstance(frames, list):
        raise ValueError("O relatório não contém frame_classifications.")

    matches: list[dict[str, Any]] = []
    for frame in frames:
        if not isinstance(frame, dict):
            continue
        signals = frame.get("signals")
        timestamp = frame.get("source_video_time_seconds")
        if (
            isinstance(signals, dict)
            and signals.get("enemy_killed") is True
            and _number(timestamp)
        ):
            matches.append(frame)

    matches.sort(key=lambda item: float(item["source_video_time_seconds"]))

    clusters: list[list[dict[str, Any]]] = []
    for frame in matches:
        timestamp = float(frame["source_video_time_seconds"])
        if (
            not clusters
            or timestamp - float(clusters[-1][-1]["source_video_time_seconds"])
            > group_gap_seconds
        ):
            clusters.append([frame])
        else:
            clusters[-1].append(frame)

    windows: list[dict[str, Any]] = []
    for index, cluster in enumerate(clusters, start=1):
        times = [float(item["source_video_time_seconds"]) for item in cluster]
        first_seen = min(times)
        last_seen = max(times)
        anchor = median(times)
        evidence_start = max(0.0, first_seen - evidence_padding_seconds)
        evidence_end = last_seen + evidence_padding_seconds

        evidence: list[dict[str, Any]] = []
        group_ids: set[str] = set()
        for frame in frames:
            if not isinstance(frame, dict):
                continue
            timestamp = frame.get("source_video_time_seconds")
            if not _number(timestamp):
                continue
            timestamp = float(timestamp)
            if evidence_start <= timestamp <= evidence_end:
                lines = frame.get("recognized_lines")
                if not isinstance(lines, list):
                    lines = []
                texts = [
                    str(line.get("text", "")).strip()
                    for line in lines
                    if isinstance(line, dict) and str(line.get("text", "")).strip()
                ]
                evidence.append({
                    "time_seconds": round(timestamp, 3),
                    "classification": str(frame.get("classification", "")),
                    "text": " | ".join(texts) if texts else "(sem texto reconhecido)",
                })
                ids = frame.get("group_ids")
                if isinstance(ids, list):
                    group_ids.update(item for item in ids if isinstance(item, str))

        evidence.sort(key=lambda item: item["time_seconds"])
        windows.append({
            "review_id": f"REV-{index:02d}",
            "first_reading_seconds": round(first_seen, 3),
            "last_reading_seconds": round(last_seen, 3),
            "anchor_seconds": round(anchor, 3),
            "video_start_seconds": round(max(0.0, first_seen - before_seconds), 3),
            "video_end_seconds": round(last_seen + after_seconds, 3),
            "reading_count": len(cluster),
            "group_ids": sorted(group_ids),
            "readings": [
                {
                    "time_seconds": round(float(item["source_video_time_seconds"]), 3),
                    "classification": str(item.get("classification", "")),
                    "text": " | ".join(
                        str(line.get("text", "")).strip()
                        for line in item.get("recognized_lines", [])
                        if isinstance(line, dict) and str(line.get("text", "")).strip()
                    ),
                }
                for item in cluster
            ],
            "nearby_evidence": evidence,
        })

    return windows


def build_html(
    windows: list[dict[str, Any]],
    video_source: str,
    report_name: str,
    video_name: str,
) -> str:
    payload = json.dumps(windows, ensure_ascii=False, separators=(",", ":"))
    payload = (
        payload.replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
    )

    template = r"""<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Revisão manual de kills — DMGhostClipper</title>
<style>
:root { color-scheme: dark; font-family: Segoe UI, Arial, sans-serif; background:#10141b; color:#e8edf5; }
* { box-sizing:border-box; }
body { margin:0; padding:24px; max-width:1500px; margin-inline:auto; }
h1 { margin:0 0 8px; font-size:clamp(23px,3vw,34px); }
h2 { margin:0 0 8px; font-size:20px; }
p { line-height:1.5; color:#b9c3d1; }
.meta { color:#91a0b3; font-size:13px; overflow-wrap:anywhere; }
.notice { padding:14px 16px; border:1px solid #795d2d; background:#2b2417; border-radius:10px; margin:18px 0; line-height:1.5; }
.layout { display:grid; grid-template-columns:minmax(0,1.35fr) minmax(320px,.9fr); gap:18px; align-items:start; }
.player { position:sticky; top:12px; background:#191f29; padding:14px; border:1px solid #303a49; border-radius:12px; }
video { width:100%; max-height:72vh; background:#000; border-radius:8px; }
.player-help { font-size:13px; }
.actions { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
button { border:1px solid #536176; background:#273244; color:#f4f7fb; padding:9px 12px; border-radius:8px; cursor:pointer; font-weight:600; }
button:hover { background:#34445c; }
button.primary { background:#254a70; border-color:#4b79a7; }
button:focus, input:focus, select:focus, textarea:focus { outline:2px solid #77b8ff; outline-offset:2px; }
.windows { display:grid; gap:12px; }
.card { background:#191f29; border:1px solid #303a49; border-radius:12px; padding:15px; }
.card.active { border-color:#77b8ff; box-shadow:0 0 0 1px #77b8ff inset; }
.time { font-variant-numeric:tabular-nums; color:#a9cfff; font-size:13px; }
.reading { margin:9px 0; padding:9px 10px; background:#111720; border-radius:7px; font-family:Consolas,monospace; font-size:13px; overflow-wrap:anywhere; }
.evidence { margin-top:10px; border-top:1px solid #303a49; padding-top:8px; }
.evidence summary { cursor:pointer; color:#bfccdc; font-size:13px; }
.evidence-row { margin:7px 0; font-size:12px; color:#c5cfdd; font-family:Consolas,monospace; overflow-wrap:anywhere; }
label { display:block; font-size:13px; color:#bdc8d8; margin:9px 0 5px; }
select, input, textarea { width:100%; background:#0f151e; color:#e8edf5; border:1px solid #465366; border-radius:7px; padding:9px; font:inherit; }
.fields { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
textarea { min-height:64px; resize:vertical; }
.footer { display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin:16px 0; }
#save-state { font-size:12px; color:#9eacbd; }
.empty { padding:18px; border:1px dashed #64748b; border-radius:10px; }
@media (max-width:900px) { body { padding:13px; } .layout { grid-template-columns:1fr; } .player { position:static; } video { max-height:55vh; } }
</style>
</head>
<body>
<h1>Revisão manual — notificações ENEMY KILLED</h1>
<div class="meta">Relatório: __REPORT_NAME__ · Vídeo: __VIDEO_NAME__ · Janelas: <span id="window-count"></span></div>
<div class="notice">
<strong>Importante:</strong> revê diretamente o texto no vídeo vertical. Esta página serve para validar se a notificação lida pelo Qwen aparece mesmo na imagem. Este recorte vertical não mostra um contador de kills, por isso não é pedido qualquer valor de contador.
Leituras próximas foram agrupadas apenas para evitar rever repetidamente imagens quase iguais. Uma notificação validada visualmente é evidência do HUD; esta revisão não verifica estatísticas da partida nem identidade do alvo.
As anotações ficam neste browser; usa «Exportar revisão» para guardar um ficheiro JSON.
</div>
<div class="layout">
  <section class="player">
    <h2>Vídeo original</h2>
    <video id="source-video" controls preload="metadata" playsinline src="__VIDEO_SOURCE__"></video>
    <div class="actions">
      <button id="export-review" class="primary" type="button">Exportar revisão JSON</button>
    </div>
    <p class="player-help">Seleciona «Abrir» para saltar para o início de uma janela ou «Reproduzir janela» para ver o intervalo completo.</p>
    <p id="save-state" aria-live="polite">As alterações são guardadas localmente neste browser.</p>
  </section>
  <section>
    <div id="review-windows" class="windows"></div>
  </section>
</div>
<script id="review-data" type="application/json">__WINDOW_DATA__</script>
<script>
"use strict";
const windows = JSON.parse(document.getElementById("review-data").textContent);
const video = document.getElementById("source-video");
const container = document.getElementById("review-windows");
const saveState = document.getElementById("save-state");
const storageKey = "dmghostclipper-manual-review-visual-v2:" + location.pathname;
let activeEndTime = null;
let activeCard = null;
const statusOptions = [
  ["pending", "Por rever"],
  ["visible", "ENEMY KILLED visível no vídeo"],
  ["not_visible", "A leitura está incorreta — não aparece"],
  ["uncertain", "Incerta — texto ilegível ou ambíguo"]
];
let annotations = {};

try {
  annotations = JSON.parse(localStorage.getItem(storageKey) || "{}") || {};
} catch (_) {
  annotations = {};
}

function element(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function readAnnotation(id) {
  return annotations[id] || {status:"pending", note:""};
}

function persist() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(annotations));
    saveState.textContent = "Alterações guardadas localmente neste browser.";
  } catch (_) {
    saveState.textContent = "Não foi possível guardar automaticamente. Exporta o JSON para preservar a revisão.";
  }
}

function seekTo(seconds, card) {
  activeEndTime = null;
  video.pause();
  video.currentTime = Math.max(0, seconds);
  if (activeCard) activeCard.classList.remove("active");
  activeCard = card;
  if (activeCard) activeCard.classList.add("active");
}

function playWindow(item, card) {
  seekTo(item.video_start_seconds, card);
  activeEndTime = item.video_end_seconds;
  const result = video.play();
  if (result && typeof result.catch === "function") {
    result.catch(() => { saveState.textContent = "O browser não iniciou a reprodução. Carrega em Play no vídeo."; });
  }
}

video.addEventListener("timeupdate", () => {
  if (activeEndTime !== null && video.currentTime >= activeEndTime) {
    video.pause();
    activeEndTime = null;
  }
});

function renderWindow(item) {
  const card = element("article", "card");
  const heading = element("h2", "", item.review_id);
  const time = element("div", "time",
    "Leituras: " + item.first_reading_seconds.toFixed(2) + "–" +
    item.last_reading_seconds.toFixed(2) + " s · Janela: " +
    item.video_start_seconds.toFixed(2) + "–" + item.video_end_seconds.toFixed(2) + " s"
  );
  card.append(heading, time);

  const groups = element("p", "meta", "Grupos HUD: " + (item.group_ids.join(", ") || "não associados"));
  card.append(groups);

  const buttons = element("div", "actions");
  const openButton = element("button", "", "Abrir");
  openButton.type = "button";
  openButton.addEventListener("click", () => seekTo(item.video_start_seconds, card));
  const playButton = element("button", "primary", "Reproduzir janela");
  playButton.type = "button";
  playButton.addEventListener("click", () => playWindow(item, card));
  buttons.append(openButton, playButton);
  card.append(buttons);

  for (const reading of item.readings) {
    card.append(element("div", "reading",
      reading.time_seconds.toFixed(2) + " s — " + reading.text
    ));
  }

  if (item.nearby_evidence.length) {
    const details = element("details", "evidence");
    details.append(element("summary", "", "Ver transcrições próximas (" + item.nearby_evidence.length + ")"));
    for (const evidence of item.nearby_evidence) {
      details.append(element("div", "evidence-row",
        evidence.time_seconds.toFixed(2) + " s [" + evidence.classification + "] — " + evidence.text
      ));
    }
    card.append(details);
  }

  const annotation = readAnnotation(item.review_id);
  const statusLabel = element("label", "", "Resultado da revisão manual");
  const status = element("select");
  statusLabel.append(status);
  for (const option of statusOptions) {
    const opt = element("option", "", option[1]);
    opt.value = option[0];
    status.append(opt);
  }
  status.value = annotation.status || "pending";
  status.addEventListener("change", () => {
    annotation.status = status.value;
    annotations[item.review_id] = annotation;
    persist();
  });
  card.append(statusLabel);

  const noteLabel = element("label", "", "Texto efetivamente visível / notas");
  const note = element("textarea");
  note.placeholder = "Regista o texto que consegues ler diretamente no vídeo, por exemplo ENEMY KILLED ou ELIMINATION...";
  note.value = annotation.note || "";
  noteLabel.append(note);
  card.append(noteLabel);

  function saveFields() {
    annotation.note = note.value;
    annotation.status = status.value;
    annotations[item.review_id] = annotation;
    persist();
  }
  note.addEventListener("input", saveFields);
  return card;
}

document.getElementById("window-count").textContent = String(windows.length);
if (!windows.length) {
  container.append(element("div", "empty", "O relatório não contém leituras explícitas ENEMY KILLED."));
} else {
  for (const item of windows) container.append(renderWindow(item));
}

document.getElementById("export-review").addEventListener("click", () => {
  const result = {
    schema_version: 1,
    report: "__REPORT_NAME__",
    video: "__VIDEO_NAME__",
    exported_at: new Date().toISOString(),
    warning: "Revisão visual das notificações HUD; não verifica o contador ou as estatísticas da partida.",
    review_windows: windows,
    annotations: annotations
  };
  const blob = new Blob([JSON.stringify(result, null, 2)], {type:"application/json;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "dmghostclipper-manual-review.json";
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});
</script>
</body>
</html>
"""
    return (
        template
        .replace("__REPORT_NAME__", html.escape(report_name, quote=True))
        .replace("__VIDEO_NAME__", html.escape(video_name, quote=True))
        .replace("__VIDEO_SOURCE__", html.escape(video_source, quote=True))
        .replace("__WINDOW_DATA__", payload)
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gera uma página local para validar manualmente notificações ENEMY KILLED."
    )
    parser.add_argument("--scan-dir", required=True, type=Path)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--group-gap-seconds", type=float, default=1.0)
    parser.add_argument("--before-seconds", type=float, default=2.5)
    parser.add_argument("--after-seconds", type=float, default=3.5)
    args = parser.parse_args()

    scan_dir = args.scan_dir.expanduser().resolve(strict=True)
    video_path = args.video.expanduser().resolve(strict=True)
    if not video_path.is_file():
        raise FileNotFoundError(video_path)

    if args.report is not None:
        report_path = args.report.expanduser().resolve(strict=True)
    else:
        v2 = scan_dir / "vertical-semantic-report-v2.json"
        report_path = v2 if v2.is_file() else scan_dir / "vertical-semantic-report.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"Relatório semântico não encontrado: {report_path}")

    output_path = (
        args.output.expanduser().resolve()
        if args.output is not None
        else scan_dir / "manual-kill-review-visual.html"
    )
    if output_path.exists():
        raise FileExistsError(
            f"Não vou substituir uma revisão anterior: {output_path}. "
            "Escolhe outro --output ou move o ficheiro existente."
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    report = json.loads(report_path.read_text(encoding="utf-8"))
    windows = build_review_windows(
        report,
        group_gap_seconds=args.group_gap_seconds,
        before_seconds=args.before_seconds,
        after_seconds=args.after_seconds,
    )
    if not windows:
        raise ValueError("O relatório não contém sinais ENEMY KILLED para rever.")

    relative_video = os.path.relpath(video_path, output_path.parent).replace(os.sep, "/")
    video_source = quote(relative_video, safe="/:")
    document = build_html(windows, video_source, report_path.name, video_path.name)
    output_path.write_text(document, encoding="utf-8")

    print(json.dumps({
        "output": str(output_path),
        "video": str(video_path),
        "report": str(report_path),
        "review_windows": len(windows),
        "group_gap_seconds": args.group_gap_seconds,
        "windows": [
            {
                "review_id": item["review_id"],
                "readings": item["reading_count"],
                "first_reading_seconds": item["first_reading_seconds"],
                "last_reading_seconds": item["last_reading_seconds"],
                "play_from_seconds": item["video_start_seconds"],
                "play_to_seconds": item["video_end_seconds"],
            }
            for item in windows
        ],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
