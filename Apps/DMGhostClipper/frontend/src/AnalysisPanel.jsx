import React, { useEffect, useRef, useState } from "react";
import {
  ScanEye,
  Play,
  Check,
  Trash2,
  RotateCcw,
  X,
  AlertTriangle,
} from "lucide-react";
import { duration } from "./utils";
import AnalysisDiagnostics from './AnalysisDiagnostics';

const categories = {
  kill: "Possível eliminação",
  double_kill: "Possível Double Kill",
  triple_kill: "Possível Triple Kill",
  enemy_downed: "Inimigo derrubado",
  player_downed: "Jogador derrubado",
  player_death: "Morte do jogador",
  killcam: "Killcam do adversário",
  respawn: "A aguardar renascimento",
  redeploy: "Regresso à partida",
  multi_kill: "Possível multi-kill",
  team_wipe: "Possível team wipe",
  intense_combat: "Possível combate intenso",
  danger: "Possível situação de perigo",
  clutch: "Possível clutch",
  victory: "Possível vitória",
  unusual_reaction: "Possível reação invulgar",
  audio_peak: "Pico de áudio",
  visual_activity: "Alteração visual",
  audiovisual_activity: "Atividade audiovisual",
};
const statuses = {
  queued: "Na fila",
  running: "Em processamento",
  completed: "Concluída",
  failed: "Falhou",
  cancelled: "Cancelada",
  interrupted: "Interrompida",
};

async function request(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok)
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : "Não foi possível concluir o pedido.",
    );
  return body;
}

export default function AnalysisPanel({ job }) {
  const [analysis, setAnalysis] = useState(null);
  const [capabilities, setCapabilities] = useState(null);
  const [error, setError] = useState("");
  const [connectionError,setConnectionError] = useState("");
  const [pending, setPending] = useState(false);
  const [vision, setVision] = useState(true);
  const [transcription, setTranscription] = useState(true);
  const [cpu, setCpu] = useState(true);
  const [autoDecoder,setAutoDecoder] = useState(false);
  const [budget, setBudget] = useState(16);
  const [ocrLanguages, setOcrLanguages] = useState(null);
  const [ocrLanguage, setOcrLanguage] = useState("en-US");
  const [maskOverlay, setMaskOverlay] = useState(false);
  const [regions, setRegions] = useState('');
  const [history, setHistory] = useState([]);
  const [selectedId, setSelectedId] = useState('');
  const [showRejected, setShowRejected] = useState(false);
  const [playing, setPlaying] = useState(null);
  const alive = useRef(true);
  const selection = useRef("");
  selection.current = `${job.id}:${selectedId}`;
  const running = analysis && ["queued", "running"].includes(analysis.status);
  useEffect(() => { setSelectedId(''); setPlaying(null); }, [job.id]);

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const value = await request(selectedId ? `/api/analyses/${selectedId}` : `/api/jobs/${job.id}/analysis`);
        if (active) setAnalysis(value);
        const records = await request(`/api/jobs/${job.id}/analyses`);
        if (active) { setHistory(records); setConnectionError(""); }
      } catch (e) {
        if (active) setConnectionError(e.message);
      }
    };
    refresh();
    request("/api/analysis/ocr-languages").then(value => {if(active) setOcrLanguages(value);}).catch(() => {});
    request("/api/analysis/capabilities")
      .then((value) => {
        if (active) setCapabilities(value);
      })
      .catch((e) => {
        if (active) setConnectionError(e.message);
      });
    const timer = setInterval(refresh, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [job.id, selectedId]);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  async function act(url, body, method = "POST") {
    const selectionAtStart = selection.current;
    setPending(true);
    setError("");
    try {
      const result = await request(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (selection.current !== selectionAtStart) return;
      const targetId = url.endsWith('/analyses') ? result.id : selectedId;
      if (url.endsWith('/analyses')) setSelectedId(result.id);
      const current = await request(targetId ? `/api/analyses/${targetId}` : `/api/jobs/${job.id}/analysis`);
      if (alive.current && selection.current === `${job.id}:${targetId || ""}`) setAnalysis(current);
    } catch (e) {
      if (alive.current) setError(e.message);
    } finally {
      if (alive.current) setPending(false);
    }
  }
  const list = analysis?.candidates || [];
  const visible = list.filter((c) => showRejected || c.review !== "rejected");
  return (
    <section className="panel analysis-panel">
      <div className="panel-title">
        <h2>
          <ScanEye size={18} /> Análise de momentos
        </h2>
        <span className="tag">LOCAL · FASE 4</span>
      </div>
      <div className="analysis-body">
        <label>Execução <select aria-label="Histórico de análises" value={selectedId} onChange={e => { setSelectedId(e.target.value); setPlaying(null); }}><option value="">Mais recente</option>{history.map(h => <option value={h.id} key={h.id}>{new Date(h.created_at).toLocaleString('pt-PT')} · {statuses[h.status]}</option>)}</select></label>
        <p className="analysis-intro">
          Seleciona os métodos e revê os momentos candidatos de{" "}
          <b>{job.filename}</b>. Nenhuma deteção é automaticamente confirmada.
        </p>
        {capabilities && (
          <div className="capability-line">
            <span className={capabilities.vision ? "success" : ""}>
              Visão:{" "}
              {capabilities.vision
                ? "Gemma 3 4B disponível"
                : "modelo indisponível"}
            </span>
            <span className={capabilities.transcription ? "success" : ""}>
              Fala:{" "}
              {capabilities.transcription
                ? "Whisper base disponível"
                : "modelo indisponível"}
            </span>
          </div>
        )}
        <fieldset disabled={running || pending} className="analysis-options">
          <legend>Métodos de análise</legend>
          <label>
            <input
              type="checkbox"
              checked={vision}
              onChange={(e) => setVision(e.target.checked)}
            />{" "}
            Visão local
          </label>
          <label>
            <input
              type="checkbox"
              checked={transcription}
              onChange={(e) => setTranscription(e.target.checked)}
            />{" "}
            Transcrição local
          </label>
          <label>
            <input
              type="checkbox"
              checked={cpu}
              onChange={(e) => setCpu(e.target.checked)}
            />{" "}
            Visão em CPU
          </label>
          <label>
            Janelas visuais{" "}
            <select
              aria-label="Número de janelas visuais"
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value))}
            >
              <option value={12}>12 · rápida</option>
              <option value={16}>16 · equilibrada</option>
              <option value={20}>20 · alargada</option>
              <option value={24}>24 · alargada</option>
              <option value={48}>48 · detalhada</option>
            </select>
          </label>
        </fieldset>
<label><input type="checkbox" checked={autoDecoder} disabled={running} onChange={e => setAutoDecoder(e.target.checked)} /> Testar descodificação AV1 AMD local (fallback CPU)</label>
        <label>Idioma OCR <select value={ocrLanguage} disabled={running} onChange={e => setOcrLanguage(e.target.value)}><option value="en-US">Inglês (EUA), com fallback</option><option value="en-GB">Inglês (Reino Unido), com fallback</option><option value="pt-PT">Português</option></select></label>
        <p className="analysis-hint">OCR instalado: {ocrLanguages?.available_languages?.join(', ') || 'indisponível'}. {ocrLanguages?.fallback || ''}</p>
        <details className="evidence">
          <summary>Regiões do HUD e sobreposições</summary>
          <label><input type="checkbox" checked={maskOverlay} disabled={running} onChange={e => setMaskOverlay(e.target.checked)} /> Ignorar sobreposição inferior esquerda nos sinais visuais (perfil VOD_teste)</label>
          <button type="button" className="secondary" disabled={running} onClick={() => setRegions(JSON.stringify([{name:'notification',x:.6,y:.25,w:.4,h:.45},{name:'center',x:.35,y:.4,w:.65,h:.3},{name:'elimination',x:0,y:.72,w:1,h:.28},{name:'state',x:.05,y:.25,w:.9,h:.15}]))}>Usar perfil vertical com câmara no topo</button>
          <button type="button" className="secondary" disabled={running} onClick={() => setRegions('')}>Usar perfil horizontal</button>
          <p>OCR local Windows. Regiões opcionais em JSON: lista de objetos com name, x, y, w, h entre 0 e 1. Deixar vazio usa o perfil predefinido. A segunda região fornece o recorte ao Gemma.</p>
          <textarea aria-label="Regiões do HUD em JSON" value={regions} disabled={running} onChange={e => setRegions(e.target.value)} placeholder='[{"name":"notification","x":0.72,"y":0.1,"w":0.28,"h":0.23},{"name":"center","x":0.32,"y":0.25,"w":0.48,"h":0.32}]' />
        </details>
        <p className="analysis-hint">
          Sinais de áudio e imagem são sempre medidos. A visão usa 3 fotogramas e um recorte HUD
          por janela; a cobertura é parcial e pode perder acontecimentos.
          Desmarcar CPU deixa o Ollama escolher o hardware, sem garantia de GPU.
        </p>
        <div className="analysis-actions">
          <button
            className="primary"
            disabled={running || pending || job.status !== "stored"}
            onClick={() => {
              let hud_regions = null;
              try { hud_regions = regions.trim() ? JSON.parse(regions) : null; }
              catch { setError('JSON das regiões inválido.'); return; }
              act(`/api/jobs/${job.id}/analyses`, {
                engine_version: 4,
                ocr_language: ocrLanguage,
                video_decoder: autoDecoder ? "auto" : "cpu",
                hud_regions,
                overlay_masks: maskOverlay ? [[0,0.28,0.31,0.54]] : [],
                vision,
                transcription,
                vision_cpu: cpu,
                vision_budget: budget,
              });
            }}
          >
            <ScanEye size={16} />
            {analysis ? "Nova análise" : "Analisar vídeo"}
          </button>
          {running && (
            <button
              className="secondary"
              disabled={pending}
              onClick={() => act(`/api/analyses/${analysis.id}/cancel`, {})}
            >
              <X size={15} />
              Cancelar análise
            </button>
          )}
        </div>
        {analysis && (
          <div className="analysis-progress" aria-live="polite">
            <div>
              <b>{statuses[analysis.status]}</b>
              <span>{analysis.progress}%</span>
            </div>
            <progress
              max="100"
              value={analysis.progress}
              aria-label="Progresso da análise"
            />
            <p>{analysis.stage}</p>
            <small>
              Progresso por etapas concluídas; não é uma estimativa do tempo
              restante.
            </small>
          </div>
        )}
        {(error || connectionError) && (
          <p role="alert" className="inline-error">
            {error || connectionError}
          </p>
        )}
        {analysis?.error && (
          <p role="alert" className="inline-error">
            {analysis.error}
          </p>
        )}
        {analysis?.warnings?.length > 0 && (
          <details className="analysis-warnings">
            <summary>
              <AlertTriangle size={14} /> Limitações e avisos (
              {analysis.warnings.length})
            </summary>
            <ul>
              {analysis.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </details>
        )}
        {analysis && (
          <>
            <AnalysisDiagnostics key={analysis.id} analysis={analysis} />
            <div className="candidate-toolbar">
              <b>
                {list.filter((c) => c.review !== "rejected").length} candidatos
                · {list.filter((c) => c.review === "approved").length} aprovados
              </b>
              <label>
                <input
                  type="checkbox"
                  checked={showRejected}
                  onChange={(e) => setShowRejected(e.target.checked)}
                />
                Mostrar rejeitados
              </label>
            </div>
            {visible.length === 0 && (
              <div className="empty">
                <ScanEye size={28} />
                <h3>
                  {running
                    ? "A procurar evidências…"
                    : "Sem candidatos nesta seleção"}
                </h3>
                <p>
                  {running
                    ? "Os candidatos surgem quando as etapas de análise terminarem."
                    : "Ausência de deteções não significa ausência de acontecimentos. Consulta os avisos e a cobertura da análise."}
                </p>
              </div>
            )}
            {visible.map((candidate) => (
              <article
                key={candidate.id}
                className={`candidate ${candidate.review}`}
              >
                <div className="candidate-heading">
                  <h3>
                    {categories[candidate.category] || candidate.category}
                  </h3>
                  <span className="tag">
                    {candidate.combat_event ? ({weak:"Fraca",moderate:"Moderada",strong:"Forte"}[candidate.combat_event.confidence.level] + " · confiança heurística") : (Math.round(candidate.confidence * 100) + "% · INCERTO")}
                  </span>
                </div>
                <div className="candidate-time">
                  {duration(candidate.start)} — {duration(candidate.end)}{" "}
                  <span>
                    {candidate.review === "approved"
                      ? "Aprovado por ti"
                      : candidate.review === "rejected"
                        ? "Rejeitado na revisão"
                        : "Por rever"}
                  </span>
                </div>
                {candidate.combat_event && <div className="combat-detail">
                  <p>Ação: {candidate.combat_event.action_time == null ? 'não localizada' : duration(candidate.combat_event.action_time)} · Notificação: {duration(candidate.combat_event.notification_time)}</p>
                  <p>Origem: {candidate.combat_event.origin === 'computed_group' ? 'grupo temporal calculado' : 'notificação HUD'} · {candidate.combat_event.complete ? 'notificação acompanhada, por rever' : 'sem localização das eliminações individuais'}</p>
                  {candidate.combat_event.child_ids.length > 0 && <p>Eliminações do grupo: {candidate.combat_event.child_ids.map(id => {const child=list.find(c => c.combat_event?.id===id);return child ? duration(child.combat_event.notification_time) : id.slice(0,8);}).join(' · ')}</p>}
                  {candidate.combat_event.conflicts.map((text,i) => <p className="inline-error" key={i}>{text}</p>)}
                  <details><summary>Critérios de confiança e identidade</summary><code>{candidate.combat_event.id}</code><pre>{JSON.stringify(candidate.combat_event.confidence,null,2)}</pre></details>
                </div>}
                <p>{candidate.reason}</p>
                <small className="candidate-method">
                  Método: {candidate.method}
                </small>
                <details className="evidence">
                  <summary>Evidências ({candidate.evidence.length})</summary>
                  {candidate.evidence.map((e, i) => (
                    <div key={i}>
                      <b>
                        {duration(e.time)} ·{" "}
                        {e.kind === "ocr" ? "Leitura OCR do HUD" : e.kind === "transcript"
                          ? "Fala transcrita"
                          : e.kind === "vision_model"
                            ? "Interpretação do modelo visual"
                            : e.kind === "audio"
                              ? "Medição de áudio"
                              : "Medição visual"}
                      </b>
                      <p>{e.detail}</p>
                      {e.rms_dbfs != null && (
                        <code>
                          RMS {e.rms_dbfs} dBFS · limiar {e.threshold_dbfs} dBFS
                        </code>
                      )}
                      {e.difference != null && (
                        <code>
                          Diferença {e.difference} · limiar {e.threshold}
                        </code>
                      )}
                      {e.hud_text && (
                        <p>
                          {e.kind === 'ocr' ? 'Texto OCR do HUD' : 'Texto atribuído ao HUD pelo modelo'}: «{e.hud_text}»
                        </p>
                      )}
                      {e.image && (
                        <img
                          loading="lazy"
                          src={`/api/analyses/${analysis.id}/frames/${e.image}`}
                          alt={`Fotograma de evidência aos ${duration(e.time)}`}
                        />
                      )}
                    </div>
                  ))}
                </details>
                <div className="candidate-buttons">
                  <button
                    className="secondary"
                    disabled={!candidate.preview_available}
                    onClick={() =>
                      setPlaying(playing === candidate.id ? null : candidate.id)
                    }
                  >
                    <Play size={14} />
                    {playing === candidate.id
                      ? "Fechar vídeo"
                      : "Pré-visualizar"}
                  </button>
                  <button
                    className="secondary"
                    disabled={pending || candidate.review === "approved"}
                    onClick={() =>
                      act(
                        `/api/analyses/${analysis.id}/candidates/${candidate.id}`,
                        { state: "approved" },
                        "PATCH",
                      )
                    }
                  >
                    <Check size={14} />
                    Aprovar
                  </button>
                  {candidate.review === "rejected" ? (
                    <button
                      className="secondary"
                      disabled={pending}
                      onClick={() =>
                        act(
                          `/api/analyses/${analysis.id}/candidates/${candidate.id}`,
                          { state: "pending" },
                          "PATCH",
                        )
                      }
                    >
                      <RotateCcw size={14} />
                      Restaurar
                    </button>
                  ) : (
                    <button
                      className="secondary danger"
                      disabled={pending}
                      onClick={() => {
                        if (playing === candidate.id) setPlaying(null);
                        act(
                          `/api/analyses/${analysis.id}/candidates/${candidate.id}`,
                          { state: "rejected" },
                          "PATCH",
                        );
                      }}
                    >
                      <Trash2 size={14} />
                      Rejeitar candidato
                    </button>
                  )}
                </div>
                {candidate.preview_error && (
                  <p className="inline-error">
                    Pré-visualização indisponível: {candidate.preview_error}
                  </p>
                )}
                {playing === candidate.id && candidate.preview_available && (
                  <video
                    controls
                    preload="metadata"
                    src={`/api/analyses/${analysis.id}/candidates/${candidate.id}/preview`}
                    aria-label={`Pré-visualização ${categories[candidate.category]}`}
                  />
                )}
              </article>
            ))}
            <p className="analysis-hint">
              Eliminar retira o candidato da revisão e pode ser revertido. O
              vídeo original e as evidências permanecem intactos. Aprovar não
              altera a confiança calculada.
            </p>
          </>
        )}
      </div>
    </section>
  );
}
