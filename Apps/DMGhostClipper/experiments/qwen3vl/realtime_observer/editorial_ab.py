"""Compare an existing direct-cut montage with a local render without internal video fades."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from clip_render import Job, Project
from studio_pipeline import duration, fx, montage_checks, quality


def sample(path, seconds, fps):
    # Nine frames either side at 60 fps, small grayscale thumbnail per frame.
    start = max(0, seconds - 9 / fps)
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-ss", str(start), "-i", str(path),
        "-an", "-frames:v", "18", "-vf", "scale=54:96,format=gray",
        "-f", "rawvideo", "-"])
    area = 54 * 96
    if len(raw) != 18 * area:
        raise ValueError("Amostra de junção incompleta")
    levels = [sum(raw[i:i + area]) / area for i in range(0, len(raw), area)]
    return dict(at=round(seconds, 4), minimum=round(min(levels), 2),
                dark_frames=sum(level < 6 for level in levels))


def pcm(path, track):
    digest = hashlib.sha256()
    with subprocess.Popen([
        "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", str(path),
        "-map", f"0:a:{track}", "-f", "s16le", "-"], stdout=subprocess.PIPE) as proc:
        for chunk in iter(lambda: proc.stdout.read(65536), b""):
            digest.update(chunk)
        if proc.wait():
            raise ValueError("Erro na descodificação da pista")
    return digest.hexdigest()


def measure(project, path):
    montage_checks(path, project)
    qc = quality(path, project)
    return dict(qc=qc, audio=[pcm(path, t) for t in range(qc["audio_tracks"])],
                joins=[sample(path, t, project.fps) for t in list(fx.starts(project.cuts))[1:]])


def compare(project_path, baseline, directory):
    project = Project.load(project_path)
    if len(project.cuts) < 2 or any(c.transition != "Corte" or c.fade <= 0
                                    for c in project.cuts):
        raise ValueError("Escolhe uma montagem com cortes diretos suavizados.")
    directory.mkdir(parents=True, exist_ok=False)
    before = measure(project, baseline)
    output = directory / "B.mp4"
    Job(hard_picture_cuts=True).render(project, output)
    after = measure(project, output)
    result = dict(project_sha256=hashlib.sha256(project_path.read_bytes()).hexdigest(),
                  duration=duration(project), A=before, B=after,
                  identical_pcm=before["audio"] == after["audio"])
    (directory / "ab.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps({k: result[k] for k in ("duration", "identical_pcm")}))
    for key in ("A", "B"):
        print(key, result[key]["joins"])
    if not result["identical_pcm"]:
        raise ValueError("PCM diferente. Rever o áudio antes de aprovar.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("new_directory", type=Path)
    options = parser.parse_args()
    compare(options.project, options.baseline, options.new_directory)
