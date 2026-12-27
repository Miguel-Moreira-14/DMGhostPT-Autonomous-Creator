import React, { useEffect, useState, useRef } from 'react';
import { duration } from './utils';

export default function AnalysisDiagnostics({ analysis }) {
  const currentId = useRef(analysis.id);
  currentId.current = analysis.id;
  const [files, setFiles] = useState([]);
  const [trace, setTrace] = useState(null);
  const [validation, setValidation] = useState(null);
  const [margin, setMargin] = useState(5);
  const [error, setError] = useState('');
  const [candidate, setCandidate] = useState('');
  const [reference, setReference] = useState('R01');
  const [verdict, setVerdict] = useState('confirmed');
  const [note, setNote] = useState('');
  useEffect(() => { setFiles([]); setTrace(null); setValidation(null); setError(''); setCandidate(''); setNote(''); }, [analysis.id]);
  async function get(suffix) {
    const requestedId = analysis.id;
    const response = await fetch(`/api/analyses/${analysis.id}/${suffix}`);
    const value = await response.json();
    if (currentId.current !== requestedId) throw new DOMException('Pedido antigo ignorado', 'AbortError');
    if (!response.ok) throw new Error(value.detail || 'Pedido indisponível.');
    return value;
  }
  async function loadFiles() {
    try { setFiles((await get('diagnostics')).files); setError(''); }
    catch(e) { if (e.name !== 'AbortError') setError(e.message); }
  }
  return <div className="analysis-diagnostics">
    <details className="evidence" onToggle={e => { if (e.currentTarget.open) loadFiles(); }}>
      <summary>Diagnóstico da execução — imagens, respostas e rejeições</summary>
      <p>As análises antigas conservam apenas os registos existentes. Cada ficheiro pertence a esta execução.</p>
      <button className="secondary" onClick={loadFiles}>Atualizar registos</button>
      <select aria-label="Ficheiro de diagnóstico" defaultValue="" onChange={async e => {
        if (!e.target.value) return;
        try { setTrace(await get(`diagnostics/${e.target.value}`)); setError(''); }
        catch(err) { if (err.name !== 'AbortError') setError(err.message); }
      }}>
        <option value="">Selecionar registo</option>
        {files.map(file => <option key={file} value={file}>{file}</option>)}
      </select>
      {trace?.images?.map(image => <img key={image.file} loading="lazy" src={`/api/analyses/${analysis.id}/frames/${image.file}`} alt={`Imagem usada: ${image.file}`} />)}
      {trace && <pre style={{whiteSpace:'pre-wrap',maxHeight:480,overflow:'auto'}}>{JSON.stringify(trace,null,2)}</pre>}
    </details>
    <details className="evidence">
      <summary>Validação independente — referência humana</summary>
      <p>Esta comparação não cria deteções. O conjunto humano associado ao vídeo é independente do motor. Sem referência, não são calculadas métricas de precisão ou recall.</p>
      <label>Margem temporal (segundos) <input aria-label="Margem de validação" type="number" min="0" max="60" step="0.5" value={margin} onChange={e => setMargin(Number(e.target.value))} /></label>
      <button className="secondary" onClick={async () => {
        try { setValidation(await get(`validation?tolerance=${margin}`)); setError(''); }
        catch(e) { if (e.name !== 'AbortError') setError(e.message); }
      }}>Comparar com a referência</button>
      {validation && <>
        <p>Coincidência temporal: {validation.references_with_temporal_candidate}/{validation.reference_count} · Evidência compatível: {validation.references_with_compatible_evidence}/{validation.reference_count} · Confirmações humanas: {validation.confirmed_true_positives}/{validation.reference_count}</p>
        <p>Falsos positivos confirmados: {validation.confirmed_false_positives}. Por adjudicar: {validation.unadjudicated_candidate_ids.length}. Precisão: {validation.precision_on_adjudicated_candidates == null ? 'indeterminada' : `${Math.round(validation.precision_on_adjudicated_candidates*100)}%`}. Recall: {validation.recall_final == null ? 'pendente de revisão' : `${Math.round(validation.recall_final*100)}%`}.</p>
        <p>{validation.warning}</p>
        <table><thead><tr><th>Referência</th><th>Categoria</th><th>Temporal</th><th>Evidência compatível</th><th>Confirmada</th></tr></thead>
          <tbody>{validation.events.map(row => <tr key={row.id}><td>{duration(row.time_seconds)}</td><td>{row.label}</td><td>{row.temporal_candidate_ids.length ? 'Sim' : 'Não'}</td><td>{row.compatible_evidence_candidate_ids.length ? 'Sim, por rever' : 'Não'}</td><td>{row.confirmed_candidate_id ? 'Sim' : 'Não'}</td></tr>)}</tbody>
        </table>
        <fieldset>
          <legend>Adjudicação humana — separada da aprovação do clip</legend>
          <select aria-label="Candidato a adjudicar" value={candidate} onChange={e => setCandidate(e.target.value)}><option value="">Selecionar candidato</option>{validation.review_candidates.map(c => <option value={c.id} key={c.id}>{duration(c.start)} · {c.category}</option>)}</select>
          <select aria-label="Referência a confirmar" value={reference} onChange={e => setReference(e.target.value)}>{validation.events.map(r => <option value={r.id} key={r.id}>{r.time_display} · {r.label}</option>)}</select>
          <select aria-label="Decisão humana" value={verdict} onChange={e => setVerdict(e.target.value)}><option value="confirmed">Confirmar com evidência</option><option value="false_positive">Falso positivo confirmado</option><option value="pending">Restaurar para pendente</option></select>
          <textarea aria-label="Evidência da decisão humana" placeholder="Descreve o que verificaste no vídeo, os tempos e a evidência. Para Double Kill, confirma as duas eliminações." value={note} onChange={e => setNote(e.target.value)} />
          <button className="secondary" disabled={!candidate || note.trim().length<10} onClick={async () => {
            try {
              const requestedId=analysis.id;
              const response=await fetch(`/api/analyses/${analysis.id}/validation/reviews`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({candidate_id:candidate,reference_id:reference,verdict,reviewer:'Utilizador local',evidence_note:note,tolerance:margin})});
              const result=await response.json();
              if (currentId.current !== requestedId) return;
              if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Decisão inválida.');
              setValidation(result); setError('');
            } catch(e) { if (e.name !== 'AbortError') setError(e.message); }
          }}>Guardar decisão de validação</button>
        </fieldset>
      </>}
    </details>
    {error && <p role="alert" className="inline-error">{error}</p>}
  </div>;
}
