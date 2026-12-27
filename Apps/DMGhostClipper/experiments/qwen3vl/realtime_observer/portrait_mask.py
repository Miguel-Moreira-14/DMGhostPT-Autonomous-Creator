"""Local person segmentation. Only lossless grayscale masks are cached."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import os
ROOT=Path(os.getenv("DMG_HOME",Path(__file__).resolve().parents[3]))
MODEL=Path(os.getenv("DMG_MASK_MODEL",ROOT/"models/selfie_segmentation.onnx"))
SHA="1511ab5564cb0ae179cba9bcad6ad931003ccc71656f11fd270967023678c6a5"
PYTHON=Path(sys.executable)
CACHE=ROOT/"data/editor/masks"
FPS=30
PERSON="IA · Pessoa"
BLUR="IA · Desfocar fundo"


def infer():
    import numpy as np
    import onnxruntime as ort
    if hashlib.sha256(MODEL.read_bytes()).hexdigest()!=SHA:
        raise ValueError("Modelo de segmentação inesperado.")
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=3
    opts.inter_op_num_threads=1
    model=ort.InferenceSession(str(MODEL),opts,providers=["CPUExecutionProvider"])
    entry=model.get_inputs()[0].name
    prev=None
    while True:
        data=sys.stdin.buffer.read(256*256*3)
        if not data:
            return
        frame=np.frombuffer(data,dtype=np.uint8).reshape(1,256,256,3).astype(np.float32)/255
        mask=model.run(None,{entry:frame})[0].squeeze()
        # Smooth small fluctuations, follow abrupt motion without ghost trails.
        if prev is not None:
            mask=np.where(np.abs(prev-mask)<.22,.55*mask+.45*prev,mask)
        prev=mask
        mask=np.clip((mask-.24)/.54,0,1)
        sys.stdout.buffer.write((mask*mask*(3-2*mask)*255).astype(np.uint8).tobytes())


def filename(path,start,end):
    src=Path(path)
    meta=src.stat()
    key=f"{SHA}:v1:{src.resolve()}:{meta.st_size}:{meta.st_mtime_ns}:{start:.6f}:{end:.6f}"
    return CACHE/(hashlib.sha256(key.encode()).hexdigest()+".mkv")


def build(job,path,start,end):
    from clip_render import FLAGS, VIDEO, media, check
    media(path,VIDEO)
    check(start,0,86400)
    check(end,start+.04,172800)
    if not PYTHON.is_file() or not MODEL.is_file():
        raise ValueError("Falta o modelo local ou o ambiente ONNX do Clipper.")
    CACHE.mkdir(parents=True,exist_ok=True)
    target=filename(path,start,end)
    if target.is_file():
        return target
    common=["ffmpeg","-v","error","-nostdin","-threads","2"]
    decoder=common+["-ss",str(start),"-t",str(end-start),"-protocol_whitelist","file,pipe","-i",path,
             "-an","-vf",f"fps={FPS},scale=256:256:flags=bicubic","-pix_fmt","rgb24","-f","rawvideo","pipe:1"]
    with tempfile.TemporaryDirectory(dir=CACHE) as folder:
        result=Path(folder)/"mask.mkv"
        job.progress=(Path(folder)/"progress.txt",end-start)
        encoder=common+["-progress",str(job.progress[0]),"-f","rawvideo","-pix_fmt","gray","-s","256x256",
                        "-r",str(FPS),"-i","pipe:0","-c:v","ffv1",str(result)]
        processes=[]
        def launch(args,stdin,stdout):
            proc=subprocess.Popen(args,stdin=stdin,stdout=stdout,stderr=subprocess.DEVNULL,creationflags=FLAGS)
            processes.append(proc)
            return proc
        try:
            dec=launch(decoder,subprocess.DEVNULL,subprocess.PIPE)
            ai=launch([str(PYTHON),"-B",str(Path(__file__).resolve())],dec.stdout,subprocess.PIPE)
            dec.stdout.close()
            enc=launch(encoder,ai.stdout,subprocess.DEVNULL)
            ai.stdout.close()
            while any(p.poll() is None for p in processes):
                if job.cancelled.wait(.05):
                    raise InterruptedError("Recorte cancelado.")
                if any(p.poll() not in (0,None) for p in processes):
                    break
            if any(p.poll()!=0 for p in processes) or not result.exists() or result.stat().st_size<600:
                raise RuntimeError("Não foi possível gerar a máscara IA. Verifica o modelo e o vídeo.")
            result.replace(target)
        finally:
            for proc in reversed(processes):
                if proc.poll() is None:
                    proc.terminate()
                proc.wait()
                if proc.stdout:
                    proc.stdout.close()
    return target


def source_args(obj,start,length):
    path=filename(obj.path,obj.ai_start,obj.ai_end)
    if start<obj.ai_start-.001 or start+length>obj.ai_end+.05 or not path.is_file():
        raise ValueError("Volta a gerar o recorte IA para o novo intervalo do vídeo.")
    return ["-ss",str(max(0,start-obj.ai_start)),"-t",str(length),"-threads","1","-i",str(path)]


if __name__=="__main__":
    infer()



