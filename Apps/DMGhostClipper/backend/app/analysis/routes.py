import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal

from .providers import capabilities


class HUDRegion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1,max_length=40)
    x: float = Field(ge=0,lt=1)
    y: float = Field(ge=0,lt=1)
    w: float = Field(gt=0,le=1)
    h: float = Field(gt=0,le=1)

    @model_validator(mode='after')
    def inside(self):
        if self.x+self.w>1 or self.y+self.h>1:
            raise ValueError('Região fora da imagem.')
        return self


class AnalysisOptions(BaseModel):
    model_config = ConfigDict(extra='forbid')
    vision: bool = True
    transcription: bool = True
    vision_cpu: bool = True
    vision_budget: int = Field(default=12, ge=1, le=60)
    engine_version: Literal[2,3,4] = 3
    ocr_language: Literal['en-US','en-GB','pt-PT'] = 'en-US'
    video_decoder: Literal['cpu','auto'] = 'cpu'
    group_gap: float = Field(default=5,gt=0,le=15)
    group_max_duration: float = Field(default=10,gt=0,le=30)
    hud_patterns: dict[str,str] | None = None
    ocr: bool = True
    burst_budget: int = Field(default=12, ge=0, le=30)
    second_pass_budget: int = Field(default=2,ge=0,le=5)
    overlay_masks: list[tuple[float,float,float,float]] = Field(default_factory=list, max_length=10)
    hud_regions: list[HUDRegion] | None = Field(default=None,min_length=2,max_length=10)

    @model_validator(mode='after')
    def masks_inside(self):
        import math
        for x,y,w,h in self.overlay_masks:
            if not all(math.isfinite(v) for v in (x,y,w,h)) or min(x,y)<0 or min(w,h)<=0 or x+w>1 or y+h>1:
                raise ValueError('Máscara fora da imagem.')
        if self.group_max_duration < self.group_gap: raise ValueError('Duração do grupo inferior ao intervalo entre eliminações.')
        if self.hud_patterns:
            from .detection_v4 import PATTERNS
            if set(self.hud_patterns)!=set(PATTERNS): raise ValueError('Categorias dos padrões HUD inválidas.')
            for pattern in self.hud_patterns.values():
                if len(pattern)>300: raise ValueError('Padrão HUD demasiado longo.')
                try: re.compile(pattern)
                except re.error as exc: raise ValueError('Padrão HUD inválido.') from exc
        return self


class Review(BaseModel):
    state: Literal['pending','approved','rejected']


class ValidationReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    candidate_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    reference_id: str | None = None
    verdict: Literal['confirmed','false_positive','pending']
    reviewer: str = Field(min_length=1,max_length=100)
    evidence_note: str = Field(min_length=10,max_length=2000)
    tolerance: float = Field(default=5,ge=0,le=60)


def router(engine):
    api = APIRouter(prefix='/api')

    @api.get('/analysis/capabilities')
    def available():
        return capabilities(engine.model_dir)

    @api.get('/analysis/ocr-languages')
    def ocr_languages():
        from .ocr import WindowsOCR
        from threading import Event
        worker=None
        try:
            worker=WindowsOCR(language='en-US')
            return worker.request({'probe':True},Event())
        except Exception as exc: return {'available':False,'error':str(exc),'available_languages':[]}
        finally:
            if worker:worker.close()

    @api.post('/jobs/{job_id}/analyses',status_code=202)
    def start(job_id: str, options: AnalysisOptions):
        if not engine.store.get(job_id):
            raise HTTPException(404,'Trabalho não encontrado.')
        try:
            key = engine.start(job_id,options.model_dump())
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return engine.repo.get(key)

    @api.get('/jobs/{job_id}/analysis')
    def latest(job_id: str):
        if not engine.store.get(job_id):
            raise HTTPException(404,'Trabalho não encontrado.')
        return engine.repo.latest(job_id)

    @api.get('/analyses/{analysis_id}')
    def get(analysis_id: str):
        result = engine.repo.get(analysis_id)
        if not result:
            raise HTTPException(404,'Análise não encontrada.')
        return result

    @api.post('/analyses/{analysis_id}/cancel')
    def cancel(analysis_id: str):
        if not engine.cancel(analysis_id):
            raise HTTPException(409,'Esta análise não está em execução.')
        return {'status':'cancelling'}

    @api.patch('/analyses/{analysis_id}/candidates/{candidate_id}')
    def review(analysis_id: str,candidate_id: str, body: Review):
        if not engine.repo.review(analysis_id,candidate_id,body.state):
            raise HTTPException(404,'Candidato não encontrado.')
        return {'state':body.state}

    @api.get('/analyses/{analysis_id}/candidates/{candidate_id}/preview')
    def preview(analysis_id: str,candidate_id: str):
        filename = engine.repo.preview_path(analysis_id,candidate_id)
        if not filename or not re.fullmatch(r'[a-f0-9]{32}',analysis_id):
            raise HTTPException(404,'Pré-visualização ainda não disponível.')
        path = engine.root/analysis_id/filename
        if not path.is_file():
            raise HTTPException(404,'Pré-visualização não encontrada.')
        # Starlette FileResponse implements byte ranges for browser seeking.
        return FileResponse(path,media_type='video/mp4')

    @api.get('/analyses/{analysis_id}/frames/{filename}')
    def frame(analysis_id: str,filename: str):
        if not re.fullmatch(r'[a-f0-9]{32}',analysis_id) or not re.fullmatch(r'(window-\d+-[0123]|hud-\d{6}|burst-\d+-\d{3}|crop-\d+-\d+)\.jpg',filename):
            raise HTTPException(404,'Fotograma não encontrado.')
        path = engine.root/analysis_id/filename
        if not path.is_file():
            raise HTTPException(404,'Fotograma não encontrado.')
        return FileResponse(path,media_type='image/jpeg')

    @api.get('/analyses/{analysis_id}/diagnostics')
    def diagnostics(analysis_id: str):
        if not re.fullmatch(r'[a-f0-9]{32}',analysis_id) or not engine.repo.get(analysis_id):
            raise HTTPException(404,'Análise não encontrada.')
        folder=engine.root/analysis_id
        return {'files': sorted(p.name for p in folder.glob('*.json')),
                'legacy':not (folder/'selection.json').exists()}

    @api.get('/analyses/{analysis_id}/diagnostics/{filename}')
    def diagnostic_file(analysis_id: str,filename: str):
        if not re.fullmatch(r'[a-f0-9]{32}',analysis_id) or not re.fullmatch(r'(vision-\d+|window-error-\d+|summary|selection|burst-selection|state-intervals|observations|combat-events|clip-events|fusion-decisions|visual-signals|audio-signals|ocr-all|ocr-decisions|speech-decisions|dedup-decisions|transcript)\.json',filename):
            raise HTTPException(404,'Diagnóstico não encontrado.')
        path=engine.root/analysis_id/filename
        if not path.is_file(): raise HTTPException(404,'Diagnóstico ainda não disponível.')
        return FileResponse(path,media_type='application/json')

    @api.get('/analyses/{analysis_id}/validation')
    def validation(analysis_id: str,tolerance: float=5):
        from .validation import evaluate_analysis
        analysis=engine.repo.get(analysis_id)
        if not analysis: raise HTTPException(404,'Análise não encontrada.')
        try: return evaluate_analysis(engine,analysis,tolerance)
        except ValueError as exc: raise HTTPException(422,str(exc)) from exc

    @api.get('/jobs/{job_id}/analyses')
    def history(job_id: str):
        with engine.store.connect() as db:
            return [dict(row) for row in db.execute('SELECT id,status,created_at,finished_at FROM analyses WHERE job_id=? ORDER BY created_at DESC',(job_id,))]

    @api.post('/analyses/{analysis_id}/validation/reviews')
    def adjudicate(analysis_id: str,body: ValidationReview):
        from .validation import append_review
        analysis=engine.repo.get(analysis_id)
        if not analysis: raise HTTPException(404,'Análise não encontrada.')
        if not any(c['id']==body.candidate_id for c in analysis['candidates']):
            raise HTTPException(404,'Candidato não encontrado.')
        try: return append_review(engine,analysis,body.model_dump(exclude={'tolerance'}),body.tolerance)
        except ValueError as exc: raise HTTPException(422,str(exc)) from exc

    return api
