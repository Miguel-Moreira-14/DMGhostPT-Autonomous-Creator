"""Direct OBS input. Group closed Aitum recordings without copying video. All names use local wall time."""

import re
from datetime import datetime
from pathlib import Path

DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
GAME = re.compile(r"\d\d-\d\d-\d\d(?:-[0-9a-f]{8,64})?")


def safe_directory(root, path):
    root = root.resolve()
    if not path.resolve().is_relative_to(root):
        raise ValueError("O arquivo não pode sair da pasta configurada.")
    path.mkdir(parents=True, exist_ok=True)
    return path


def day_folder(root, when=None):
    when = when or datetime.now()
    return safe_directory(root, root / when.strftime("%Y-%m-%d"))


def dated_folders(root, when=None, full=True):
    today = day_folder(root, when)
    for day in list(root.iterdir()) if full else [today]:
        if (
            not DAY.fullmatch(day.name)
            or not day.is_dir()
            or day.is_symlink()
            or day.is_junction()
        ):
            continue
        yield day, "backtrack"
        for game in day.iterdir():
            if (
                GAME.fullmatch(game.name)
                and game.is_dir()
                and not game.is_symlink()
                and not game.is_junction()
            ):
                yield game, "game"


def locate(p, root, kind):
    """Classify a completed file without creating a second media file."""
    root = Path(root).resolve()
    p = p.resolve()
    if not p.is_relative_to(root):
        return kind, ""
    parts = p.relative_to(root).parts
    if any(s.casefold() == "clips" for s in parts[:-1]):
        raise ValueError("Não reimportar uma exportação.")
    if len(parts) == 2 and DAY.fullmatch(parts[0]):
        return "backtrack", ""
    if len(parts) == 3 and DAY.fullmatch(parts[0]) and GAME.fullmatch(parts[1]):
        return "game", str(safe_directory(root, p.parent / "Clips"))
    return kind, ""


def classify(p, kind, settings):
    if kind:
        return kind
    if re.search(
        r"^DMG-[0-9a-f]{32}|(?:^|[-_ ])backtrack(?:$|[-_ ])|-vertical$", p.stem, re.I
    ):
        return "backtrack"
    if (
        settings["backtrack"]
        and p.parent == Path(settings["backtrack"]).resolve()
        and p.parent != Path(settings["recordings"]).resolve()
    ):
        return "backtrack"
    return "game"


def game_paths(path):
    """Use a same-volume rename only after confirming a complete daily recording."""
    day=path.parent
    if not DAY.fullmatch(day.name) or not re.fullmatch(r"Backtrack-\d\d-\d\d-\d\d",path.stem,re.I):
        raise ValueError("Nome de gravação inesperado")
    clock=path.stem[-8:]
    folder=day/clock
    for part in (folder,folder/"Clips"):
        if part.is_symlink() or part.is_junction():
            raise ValueError("Pasta de partida redirecionada")
    clips=safe_directory(day,folder/"Clips")
    target=folder/f"Original-{day.name}_{clock}{path.suffix}"
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Já existe uma gravação em {target}")
    return target,clips


def daily_recording(path, duration):
    """Aitum uses the same filename template for recordings and replay saves."""
    if not re.fullmatch(r"Backtrack-\d\d-\d\d-\d\d", path.stem, re.I):
        return False
    stat = path.stat()
    # Windows birth time precedes the end by the capture duration for a
    # recording. A replay is written in a burst after the save request.
    return duration >= 5 and abs(stat.st_mtime - stat.st_ctime - duration) <= 2
