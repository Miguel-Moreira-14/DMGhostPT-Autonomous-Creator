import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Ghost,
  House,
  Plus,
  History,
  Settings,
  Layers,
  Info,
  ShieldCheck,
  UploadCloud,
  Film,
  Scissors,
  Captions,
  Hash,
  ArrowUpRight,
  Check,
  X,
  Clock,
  HardDrive,
  Monitor,
  CircleAlert,
} from "lucide-react";
import { bytes, duration, validateFile } from "./utils";
import "./styles.css";
import AnalysisPanel from "./AnalysisPanel";

const states = {
  uploading: "A receber vídeo",
  validating: "A validar vídeo",
  stored: "Guardado",
  failed: "Falhou",
};
function App() {
  const [page, setPage] = useState("Início");
  const [jobs, setJobs] = useState([]);
  const [health, setHealth] = useState(null);
  const [connected, setConnected] = useState(false);
  const [selected, setSelected] = useState(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);
  const input = useRef(null),
    xhr = useRef(null);
  async function refresh() {
    try {
      const [a, b] = await Promise.all([
        fetch("/api/jobs"),
        fetch("/api/health"),
      ]);
      if (!a.ok || !b.ok) throw new Error();
      const [list, status] = await Promise.all([a.json(), b.json()]);
      setJobs(list);
      setHealth(status);
      setConnected(true);
    } catch {
      setConnected(false);
    }
  }
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    const warn = (event) => {
      if (busy) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);
  const active = jobs.find((job) => job.id === selected) || jobs[0];
  function upload(file) {
    if (!file || busy) return;
    setError("");
    setMessage("");
    const invalid = validateFile(
      file,
      health?.max_upload_bytes || 32 * 1024 ** 3,
    );
    if (invalid) {
      setError(invalid);
      return;
    }
    setBusy(true);
    setProgress(0);
    const request = new XMLHttpRequest();
    xhr.current = request;
    request.open("POST", "/api/jobs");
    request.setRequestHeader("X-Filename", encodeURIComponent(file.name));
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (e) => {
      if (e.lengthComputable)
        setProgress(Math.round((e.loaded / e.total) * 100));
    };
    request.onload = () => {
      let result;
      try {
        result = JSON.parse(request.responseText);
      } catch {
        result = { detail: "Resposta inválida do servidor." };
      }
      if (request.status === 201) {
        setSelected(result.id);
        setMessage(
          "Vídeo validado e guardado localmente. Podes iniciar a análise de momentos.",
        );
      } else
        setError(
          typeof result.detail === "string"
            ? result.detail
            : "Não foi possível carregar o vídeo.",
        );
      setBusy(false);
      refresh();
    };
    request.onerror = () => {
      setError(
        "A ligação ao servidor foi interrompida. Verifica o histórico antes de repetir.",
      );
      setBusy(false);
      refresh();
    };
    request.onabort = () => {
      setMessage("Transferência cancelada. Consulta o estado no histórico.");
      setBusy(false);
      refresh();
    };
    request.send(file);
  }
  const navigation = [
    [House, "Início"],
    [Plus, "Novo projeto"],
    [History, "Histórico"],
    [Settings, "Definições"],
    [Layers, "Modelos / Estilo"],
    [Info, "Sobre"],
  ];
  function navigate(label) {
    setPage(label === "Novo projeto" ? "Início" : label);
    if (label === "Novo projeto") input.current?.click();
  }
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="DMGhost Clipper início">
          <div className="brand-icon">
            <Ghost size={30} />
          </div>
          <div>
            DMGHOST
            <strong>
              CLIPPER<span> / LOCAL</span>
            </strong>
          </div>
        </a>
        <div className="nav-caption">ESPAÇO DE TRABALHO</div>
        <nav aria-label="Navegação principal">
          {navigation.map(([Icon, label]) => (
            <button
              key={label}
              className={page === label ? "nav-item active" : "nav-item"}
              onClick={() => navigate(label)}
            >
              <Icon size={19} />
              {label}
              {label === "Histórico" && <small>{jobs.length}</small>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <ShieldCheck size={19} />
          <div>
            O teu jogo. Os teus dados.<small>Processamento 100% local</small>
          </div>
        </div>
        <div className="version">
          DMGHOST CLIPPER <span>v0.4.0</span>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span>
            WORKSPACE <span className="slash">/</span> <b>{page}</b>
          </span>
          <div className="local-badge">
            <i className={connected ? "online" : "offline"} />
            {connected ? "Servidor local ligado" : "Servidor indisponível"}
          </div>
        </header>
        <main>
          <section className="hero">
            <div className="eyebrow">
              <span /> CALL OF DUTY · WARZONE
            </div>
            <h1>
              As tuas jogadas.
              <br />
              <em>O próximo grande clip.</em>
            </h1>
            <p>
              O teu espaço para transformar gravações em momentos para
              partilhar.
            </p>
            <div className="hero-mark" aria-hidden="true">
              <Ghost />
              <span>DMG</span>
            </div>
            <div className="hero-footer">
              <span>
                <ShieldCheck size={14} /> PRIVADO POR NATUREZA
              </span>
              <span>SEM CLOUD. SEM SUBSCRIÇÕES.</span>
            </div>
          </section>
          {!connected && (
            <div className="notice error" role="alert">
              Não foi possível contactar o backend. Inicia o servidor e aguarda
              a ligação.
            </div>
          )}
          {error && (
            <div className="notice error" role="alert">
              <CircleAlert size={18} />
              {error}
              <button aria-label="Fechar erro" onClick={() => setError("")}>
                <X size={16} />
              </button>
            </div>
          )}
          {message && (
            <div className="notice" role="status">
              <Check size={18} />
              {message}
            </div>
          )}
          <input
            ref={input}
            type="file"
            className="file-input"
            accept=".mp4,.mkv,.mov"
            aria-label="Selecionar vídeo"
            onChange={(event) => {
              upload(event.target.files?.[0]);
              event.target.value = "";
            }}
            disabled={busy || !connected}
          />
          {page === "Início" && (
            <div className="content-grid">
              <div className="main-column">
                <section className="panel upload-panel">
                  <div className="panel-title">
                    <h2>
                      <UploadCloud size={18} /> Novo projeto
                    </h2>
                    <span className="step">01 / IMPORTAR</span>
                  </div>
                  <div
                    className={`dropzone ${drag ? "drag" : ""}`}
                    onDragOver={(event) => {
                      event.preventDefault();
                      setDrag(true);
                    }}
                    onDragLeave={() => setDrag(false)}
                    onDrop={(event) => {
                      event.preventDefault();
                      setDrag(false);
                      if (!connected) return;
                      if (event.dataTransfer.files.length !== 1) {
                        setError("Carrega um vídeo de cada vez.");
                        return;
                      }
                      upload(event.dataTransfer.files[0]);
                    }}
                  >
                    <div className="upload-symbol">
                      <UploadCloud size={36} />
                    </div>
                    <h3>O próximo clip começa aqui.</h3>
                    <p>
                      Arrasta a tua gravação para esta área ou seleciona um
                      ficheiro.
                    </p>
                    <button
                      className="primary"
                      disabled={busy || !connected}
                      onClick={() => input.current.click()}
                    >
                      <Plus size={17} />
                      Selecionar vídeo
                    </button>
                    <div className="formats">
                      <span>MP4</span>
                      <span>MKV</span>
                      <span>MOV</span>
                      <b>Até 32 GB por vídeo</b>
                    </div>
                  </div>
                  <div className="upload-foot">
                    <ShieldCheck size={14} />O original permanece intacto. A
                    cópia fica apenas neste computador.
                  </div>
                </section>
                {busy && (
                  <section className="panel transfer" aria-live="polite">
                    <div>
                      <b>
                        {progress < 100
                          ? "A transferir para o servidor local"
                          : "A validar o conteúdo do vídeo"}
                      </b>
                      <span>
                        {progress < 100 ? `${progress}%` : "Aguarda…"}
                      </span>
                    </div>
                    <progress
                      value={progress}
                      max="100"
                      aria-label="Progresso da transferência"
                    />
                    {progress < 100 ? (
                      <button
                        className="text-button"
                        onClick={() => xhr.current?.abort()}
                      >
                        Cancelar transferência
                      </button>
                    ) : (
                      <p>A validação pode demorar até 60 segundos.</p>
                    )}
                  </section>
                )}
                <section className="panel">
                  <div className="panel-title">
                    <h2>
                      <Film size={18} /> Trabalhos recentes{" "}
                      <span className="count">{jobs.length}</span>
                    </h2>
                    <button
                      className="text-button"
                      onClick={() => setPage("Histórico")}
                    >
                      Ver histórico <ArrowUpRight size={14} />
                    </button>
                  </div>
                  {jobs.length ? (
                    jobs
                      .slice(0, 4)
                      .map((job) => (
                        <Job
                          key={job.id}
                          job={job}
                          selected={active?.id === job.id}
                          onClick={() => setSelected(job.id)}
                        />
                      ))
                  ) : (
                    <div className="empty">
                      <Film size={30} />
                      <h3>À espera da primeira gravação</h3>
                      <p>
                        Os teus vídeos e respetivos estados vão aparecer aqui.
                      </p>
                    </div>
                  )}
                </section>
                {active?.status === "stored" && (
                  <AnalysisPanel key={active.id} job={active} />
                )}
                <section className="panel future">
                  <div className="panel-title">
                    <h2>
                      <Scissors size={18} /> Clips
                    </h2>
                    <span className="tag">NUMA PRÓXIMA FASE</span>
                  </div>
                  <div className="empty">
                    <Scissors size={30} />
                    <h3>Primeiro, a tua gravação.</h3>
                    <p>
                      Revê os candidatos na área de análise. A exportação final
                      e as legendas ficam para uma fase posterior.
                    </p>
                  </div>
                </section>
              </div>
              <aside className="details-column">
                <section className="panel">
                  <div className="panel-title">
                    <h2>
                      <Film size={18} /> Resumo do projeto
                    </h2>
                  </div>
                  {active ? (
                    <>
                      <div className="summary-file">
                        <Film size={25} />
                        <b>{active.filename}</b>
                      </div>
                      <dl>
                        <div>
                          <dt>Estado</dt>
                          <dd
                            className={
                              active.status === "stored" ? "success" : ""
                            }
                          >
                            {states[active.status]}
                          </dd>
                        </div>
                        <div>
                          <dt>Tamanho recebido</dt>
                          <dd>{bytes(active.size)}</dd>
                        </div>
                        <div>
                          <dt>Duração</dt>
                          <dd>{duration(active.duration)}</dd>
                        </div>
                        <div>
                          <dt>Resolução</dt>
                          <dd>
                            {active.width
                              ? `${active.width} × ${active.height}`
                              : "—"}
                          </dd>
                        </div>
                        <div>
                          <dt>Clips gerados</dt>
                          <dd>—</dd>
                        </div>
                      </dl>
                      {active.error && (
                        <p className="inline-error">{active.error}</p>
                      )}
                    </>
                  ) : (
                    <div className="summary-placeholder">
                      <Film size={28} />
                      <p>
                        Carrega um vídeo para consultar os detalhes do projeto.
                      </p>
                    </div>
                  )}
                  <div className="summary-note">
                    <span className="tiny-dot" />{" "}
                    {active?.status === "stored"
                      ? "Guardado. Disponível para análise local."
                      : "Os detalhes apresentados correspondem a dados reais."}
                  </div>
                </section>
                <section className="panel roadmap">
                  <div className="panel-title">
                    <h2>O que vem a seguir</h2>
                    <span className="tag">FUTURO</span>
                  </div>
                  {[
                    [
                      Scissors,
                      "Os melhores momentos",
                      "Exportação dos momentos aprovados",
                    ],
                    [
                      Captions,
                      "Duas línguas. Mais alcance.",
                      "Legendas em PT-PT e EN",
                    ],
                    [
                      Hash,
                      "Pronto para partilhar",
                      "Descrições e hashtags locais",
                    ],
                  ].map(([Icon, title, subtitle]) => (
                    <div className="roadmap-item" key={title}>
                      <Icon size={20} />
                      <div>
                        <b>{title}</b>
                        <p>{subtitle}</p>
                      </div>
                    </div>
                  ))}
                </section>
                <div className="privacy-card">
                  <ShieldCheck size={22} />
                  <h3>Fica tudo contigo.</h3>
                  <p>
                    Os vídeos nunca saem do teu computador. Sem contas, sem
                    uploads para serviços externos.
                  </p>
                </div>
              </aside>
            </div>
          )}
          {page === "Histórico" && (
            <section className="panel">
              <div className="panel-title">
                <h2>
                  <History size={19} /> Histórico de trabalhos
                </h2>
                <span>Últimos 200 trabalhos</span>
              </div>
              {jobs.length ? (
                jobs.map((job) => (
                  <Job
                    key={job.id}
                    job={job}
                    selected={false}
                    onClick={() => {
                      setSelected(job.id);
                      setPage("Início");
                    }}
                  />
                ))
              ) : (
                <div className="empty">
                  <h3>Ainda não existem trabalhos.</h3>
                  <p>Começa por carregar a tua primeira gravação.</p>
                </div>
              )}
            </section>
          )}
          {page === "Definições" && (
            <section className="panel info-page">
              <h2>Definições locais</h2>
              <p>
                Esta versão utiliza configurações fixas para manter a aplicação
                simples.
              </p>
              <dl>
                <div>
                  <dt>Limite por vídeo</dt>
                  <dd>32 GB</dd>
                </div>
                <div>
                  <dt>Espaço livre</dt>
                  <dd>{bytes(health?.free_bytes)}</dd>
                </div>
                <div>
                  <dt>Processamento</dt>
                  <dd>CPU · FFmpeg e Whisper · visão configurável</dd>
                </div>
                <div>
                  <dt>Armazenamento</dt>
                  <dd>data/ no projeto</dd>
                </div>
                <div>
                  <dt>Transferências simultâneas</dt>
                  <dd>1</dd>
                </div>
              </dl>
            </section>
          )}
          {page === "Modelos / Estilo" && (
            <section className="panel info-page">
              <h2>Modelos e estilo</h2>
              <p>
                O motor usa FFmpeg para amostragem, faster-whisper/base em
                CPU/int8 para fala e Gemma 3 4B para visão. A disponibilidade
                dos modelos é verificada na área de análise.
              </p>
              <p>
                A aplicação não descarrega modelos automaticamente. O Qwen3:4b é
                textual e não é utilizado para analisar imagens. Os resultados
                são candidatos incertos sujeitos a revisão humana.
              </p>
            </section>
          )}
          {page === "Sobre" && (
            <section className="panel info-page">
              <h2>
                DMGhost Clipper <span className="tag">v0.4.0</span>
              </h2>
              <p>
                Uma aplicação pessoal para organizar gravações de Warzone,
                executada inteiramente no teu computador.
              </p>
              <p>
                Disponível: upload, validação do formato e de um fotograma,
                armazenamento local, análise modular de momentos e revisão
                persistente.
              </p>
              <p>
                A validação inicial não verifica a integridade de todos os
                fotogramas. A análise utiliza amostragem e pode omitir
                acontecimentos. As pré-visualizações são cópias locais para
                revisão, não exportações finais.
              </p>
            </section>
          )}
          <footer>
            <span>CONSTRUÍDO PARA AS TUAS MELHORES JOGADAS.</span>
            <span>
              <HardDrive size={12} /> Armazenamento local · v0.4.0
            </span>
          </footer>
        </main>
      </div>
    </div>
  );
}
function Job({ job, selected, onClick }) {
  return (
    <button className={`job ${selected ? "selected" : ""}`} onClick={onClick}>
      <div className="job-icon">
        <Film size={23} />
      </div>
      <div className="job-main">
        <b title={job.filename}>{job.filename}</b>
        <div>
          <span>
            <HardDrive size={12} />
            {bytes(job.size)}
          </span>
          <span>
            <Clock size={12} />
            {duration(job.duration)}
          </span>
          {job.width && (
            <span>
              <Monitor size={12} />
              {job.width} × {job.height}
            </span>
          )}
        </div>
        <small>{new Date(job.created_at).toLocaleString("pt-PT")}</small>
      </div>
      <span className={`status ${job.status}`}>
        {job.status === "stored" && <Check size={12} />} {states[job.status]}
      </span>
    </button>
  );
}
createRoot(document.getElementById("root")).render(<App />);
