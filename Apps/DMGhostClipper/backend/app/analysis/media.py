"""CPU FFmpeg sampling. All outputs live under an analysis-specific directory."""
import re
import subprocess
import time
import json
import shutil
from uuid import uuid4
from pathlib import Path
from threading import Event

import imageio_ffmpeg


class Cancelled(Exception):
    pass


class MediaError(Exception):
    pass


def run_ffmpeg(arguments, folder: Path, cancel: Event, timeout=1800, progress=None, duration=None):
    log = folder / 'ffmpeg.log'
    tracking = folder / 'ffmpeg.progress'
    tracking.unlink(missing_ok=True)
    command = [imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-nostdin', '-y',
               '-threads', '4', '-filter_threads', '2', '-progress', str(tracking), '-nostats', *arguments]
    began = time.monotonic()
    with log.open('wb') as error:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=error,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            while process.poll() is None:
                if cancel.wait(0.25):
                    raise Cancelled('Análise cancelada.')
                if time.monotonic() - began > timeout:
                    raise MediaError('O FFmpeg excedeu o tempo limite.')
                if progress and duration and tracking.exists():
                    values = re.findall(r'out_time_us=(\d+)', tracking.read_text(errors='replace'))
                    if values:
                        progress(min(1, int(values[-1]) / 1_000_000 / duration))
            if process.returncode:
                detail = log.read_text(errors='replace')[-2000:]
                raise MediaError('FFmpeg não conseguiu processar o vídeo. ' + detail)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            error.flush()
            trace_id=uuid4().hex[:12]
            shutil.copyfile(log,folder/f'ffmpeg-{trace_id}.log')
            with (folder/'ffmpeg-commands.jsonl').open('a',encoding='utf-8') as journal:
                journal.write(json.dumps({'arguments':command,'returncode':process.returncode,
                    'elapsed_seconds':time.monotonic()-began,'log':f'ffmpeg-{trace_id}.log'})+'\n')
    if cancel.is_set():
        raise Cancelled('Análise cancelada.')


def source_args(source, decoder=None):
    return ['-protocol_whitelist', 'file,pipe', *(['-c:v',decoder] if decoder else []), '-i', str(source)]


def sample(source, folder, cancel, duration, progress):
    """Decode audio once and inspect only one reduced visual sample every 2s."""
    visual = folder / 'visual.gray'
    audio = folder / 'audio.wav'
    # Separate outputs avoid accumulating full-resolution frames or video in RAM.
    run_ffmpeg([*source_args(source), '-map', '0:v:0', '-vf',
                'fps=1/2:start_time=0,scale=64:36,format=gray', '-an', '-f', 'rawvideo', str(visual)],
               folder, cancel, duration=duration, progress=lambda p: progress(int(p * 65)))
    # Metadata discovery without requiring an additional FFprobe download.
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-nostdin',
                             *source_args(source)], capture_output=True, timeout=30,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    has_audio = b'Audio:' in result.stderr
    if has_audio:
        run_ffmpeg([*source_args(source), '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000',
                    '-c:a', 'pcm_s16le', str(audio)], folder, cancel,
                   duration=duration, progress=lambda p: progress(65 + int(p * 35)))
    progress(100)
    return visual, audio if has_audio else None


def frame(source, timestamp, output, folder, cancel, decoder=None):
    run_ffmpeg(['-ss', str(max(0, timestamp)), *source_args(source,decoder), '-frames:v', '1',
                '-vf', 'scale=1280:-2', '-q:v', '3', str(output)], folder, cancel, timeout=90)
    if not output.exists():
        raise MediaError('Fotograma indisponível neste instante.')


def preview(source, start, end, output, folder, cancel, decoder=None):
    temporary = output.with_suffix('.partial.mp4')
    run_ffmpeg(['-ss', str(start), *source_args(source,decoder), '-t', str(end-start),
                '-map', '0:v:0', '-map', '0:a:0?', '-vf', 'scale=960:-2',
                '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '27', '-pix_fmt', 'yuv420p',
                '-threads', '4', '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart',
                str(temporary)], folder, cancel, timeout=180)
    temporary.replace(output)
