"""Resolve machine paths from build.local.json or a sibling Morphbench checkout."""
from __future__ import annotations

from pathlib import Path
import json
from types import SimpleNamespace


def local_config(start: Path | str | None = None) -> dict:
    """Machine paths for the independent checkout; never load journal internals."""
    here = Path(start or __file__).resolve()
    for candidate in (here, *here.parents):
        config = candidate / "build.local.json"
        if config.is_file():
            data = json.loads(config.read_text(encoding="utf-8-sig"))
            for key in ("mods", "pynifly", "blender", "sevenZip", "morphbench"):
                if data.get(key):
                    path = Path(data[key])
                    data[key] = str(path if path.is_absolute() else (config.parent / path).resolve())
            return data
        if (candidate / ".git").exists():
            break
    return {}


def project_paths(start: Path | str | None = None):
    """Load standalone build tools from the local configuration."""
    cfg = local_config(start)
    if cfg:
        missing = [key for key in ("mods", "pynifly", "blender", "sevenZip") if not cfg.get(key)]
        if missing:
            raise SystemExit("build.local.json: missing " + ", ".join(missing))
        return SimpleNamespace(mods=Path(cfg["mods"]), pynifly=Path(cfg["pynifly"]),
                               blender=Path(cfg["blender"]), seven_zip=Path(cfg["sevenZip"]))
    raise SystemExit("Create build.local.json in the CLAW checkout. See development/docs/core/rebuild.md")


def morphbench(start: Path | str | None = None) -> Path:
    """Prefer a configured CLI over a sibling application checkout."""
    cfg = local_config(start)
    if cfg.get("morphbench"):
        path = Path(cfg["morphbench"])
        if not path.is_file():
            raise SystemExit("build.local.json: Morphbench does not exist: %s" % path)
        return path
    here = Path(start or __file__).resolve()
    for candidate in (here, *here.parents):
        for relative in ("development/src/main/application/mb.py", "application/src/mb.py",
                         "morphbench/mb.py", "src/mb.py", "mb.py"):
            path = candidate / "morphbench" / relative
            if path.is_file():
                return path
    raise SystemExit("Set morphbench in build.local.json to the application mb.py")
