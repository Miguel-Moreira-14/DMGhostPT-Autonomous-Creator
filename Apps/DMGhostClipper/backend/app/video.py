import re
import subprocess
from pathlib import Path

import imageio_ffmpeg


class InvalidVideo(ValueError):
    pass


def inspect_video(path: Path, extension: str):
    with path.open('rb') as stream:
        header = stream.read(32)
    if extension == '.mkv':
        valid = header.startswith(b'\x1aE\xdf\xa3')
        demuxer = 'matroska'
    else:
        valid = len(header) >= 12 and header[4:8] in (b'ftyp', b'moov', b'mdat', b'wide', b'free')
        demuxer = 'mov'
    if not valid:
        raise InvalidVideo('O conteúdo não corresponde a um vídeo MP4, MKV ou MOV válido.')
    try:
        result = subprocess.run([
            imageio_ffmpeg.get_ffmpeg_exe(), '-hide_banner', '-nostdin', '-v', 'info',
            '-protocol_whitelist', 'file,pipe', '-f', demuxer, '-i', str(path),
            '-map', '0:v:0', '-frames:v', '1', '-an', '-f', 'null', '-',
        ], capture_output=True, timeout=60, encoding='utf-8', errors='replace',
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise InvalidVideo('A validação excedeu 60 segundos. Verifica o ficheiro e tenta novamente.') from exc
    if result.returncode or not re.search(r'frame=\s*[1-9]', result.stderr):
        raise InvalidVideo('Não foi possível descodificar vídeo neste ficheiro. Pode estar danificado ou conter apenas áudio.')
    duration = re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)', result.stderr)
    resolution = re.search(r'Video: [^\r\n]*?\b(\d{2,5})x(\d{2,5})\b', result.stderr)
    return {
        'duration': (int(duration[1]) * 3600 + int(duration[2]) * 60 + float(duration[3])) if duration else None,
        'width': int(resolution[1]) if resolution else None,
        'height': int(resolution[2]) if resolution else None,
    }
