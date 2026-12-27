import asyncio
import os
import shutil
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import ClientDisconnect

from .storage import Storage
from .video import InvalidVideo, inspect_video
from .analysis.engine import AnalysisEngine
from .analysis.routes import router as analysis_router

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / 'data'
MAX_BYTES = 32 * 1024**3
RESERVE_BYTES = 512 * 1024**2


def create_app(data_dir=None, max_bytes=MAX_BYTES):
    store = Storage(Path(data_dir or os.environ.get('DMGHOST_DATA_DIR', DEFAULT_DATA)))
    upload_lock = asyncio.Lock()
    engine = AnalysisEngine(store)

    @asynccontextmanager
    async def lifespan(app):
        store.recover()
        engine.repo.recover()
        yield
        engine.shutdown()

    app = FastAPI(title='DMGhost Clipper', version='0.4.0', lifespan=lifespan,
                  telemetry={'tracing': False, 'metrics': False, 'logs': False},
                  docs_url=None, redoc_url=None)
    app.state.store = store
    app.state.analysis = engine
    app.include_router(analysis_router(engine))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])

    @app.middleware('http')
    async def local_only(request: Request, call_next):
        origin = request.headers.get('origin')
        allowed = {'http://127.0.0.1:8765', 'http://localhost:8765',
                   'http://127.0.0.1:5173', 'http://localhost:5173'}
        if origin and origin not in allowed:
            return JSONResponse({'detail': 'Origem não autorizada.'}, status_code=403)
        if request.headers.get('sec-fetch-site') == 'cross-site':
            return JSONResponse({'detail': 'Acesso externo não autorizado.'}, status_code=403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    def public(job):
        return {key: value for key, value in job.items() if key != 'stored_name'}

    @app.get('/api/health')
    def health():
        return {'status': 'ok', 'version': '0.4.0', 'analysis_available': True,
                'max_upload_bytes': max_bytes, 'free_bytes': shutil.disk_usage(store.root).free}

    @app.get('/api/jobs')
    def jobs():
        return [public(job) for job in store.list()]

    @app.get('/api/jobs/{job_id}')
    def job(job_id: str):
        record = store.get(job_id)
        if not record:
            raise HTTPException(404, 'Trabalho não encontrado.')
        return public(record)

    @app.post('/api/jobs', status_code=201)
    async def upload(request: Request):
        filename = unquote(request.headers.get('x-filename', ''))
        if (not filename or len(filename) > 200 or any(c in filename for c in '/\\:')
                or any(ord(c) < 32 for c in filename)):
            raise HTTPException(400, 'Nome de ficheiro inválido.')
        extension = Path(filename).suffix.lower()
        if extension not in {'.mp4', '.mkv', '.mov'}:
            raise HTTPException(415, 'Seleciona um ficheiro MP4, MKV ou MOV.')
        declared = request.headers.get('content-length')
        try:
            expected = int(declared) if declared is not None else None
        except ValueError:
            raise HTTPException(400, 'Tamanho inválido.')
        if expected is not None and (expected <= 0 or expected > max_bytes):
            raise HTTPException(413, 'O ficheiro está vazio ou excede o limite de 32 GB.')
        if upload_lock.locked():
            raise HTTPException(409, 'Já existe um upload em curso. Aguarda a sua conclusão.')
        async with upload_lock:
            if shutil.disk_usage(store.root).free < (expected or 0) + RESERVE_BYTES:
                raise HTTPException(507, 'Não existe espaço livre suficiente no disco.')
            job_id = uuid4().hex
            temporary = store.temporary / (job_id + '.part')
            destination = store.uploads / (job_id + extension)
            store.create(job_id, filename, datetime.now(timezone.utc).isoformat())
            size = 0
            last_saved = 0
            try:
                with temporary.open('xb') as output:
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > max_bytes:
                            raise HTTPException(413, 'O ficheiro excede o limite de 32 GB.')
                        if shutil.disk_usage(store.root).free < len(chunk) + RESERVE_BYTES:
                            raise HTTPException(507, 'Espaço livre insuficiente durante o upload.')
                        await run_in_threadpool(output.write, chunk)
                        if size - last_saved >= 4 * 1024**2:
                            store.update(job_id, size=size)
                            last_saved = size
                if size == 0 or (expected is not None and size != expected):
                    raise HTTPException(400, 'Transferência vazia ou incompleta.')
                store.update(job_id, status='validating', size=size)
                metadata = await run_in_threadpool(inspect_video, temporary, extension)
                temporary.rename(destination)
                store.update(job_id, status='stored', stored_name=destination.name, **metadata)
                return public(store.get(job_id))
            except (Exception, asyncio.CancelledError) as exc:
                temporary.unlink(missing_ok=True)
                if isinstance(exc, InvalidVideo):
                    detail, code = str(exc), 422
                elif isinstance(exc, HTTPException):
                    detail, code = str(exc.detail), exc.status_code
                elif isinstance(exc, (ClientDisconnect, asyncio.CancelledError)):
                    detail, code = 'Transferência interrompida. Volta a carregar o vídeo.', 400
                else:
                    detail, code = 'Não foi possível guardar o vídeo. Verifica o espaço e as permissões.', 500
                store.update(job_id, status='failed', size=size, error=detail)
                if isinstance(exc, asyncio.CancelledError):
                    raise
                raise HTTPException(code, detail) from exc

    dist = ROOT / 'frontend' / 'dist'
    if dist.is_dir():
        app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

        @app.get('/', include_in_schema=False)
        def index():
            return FileResponse(dist / 'index.html')

    return app


app = create_app()
