"""Resolve a research data root independently of the caller's current repository."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def _config_file():
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "leanresearch" / "config.json"


def data_root(root=None) -> Path:
    if root is not None:
        return Path(root).expanduser().resolve()
    if home := os.environ.get("LEANRESEARCH_HOME"):
        return Path(home).expanduser().resolve()
    config = _config_file()
    if not config.exists():
        return Path(".leanresearch").resolve()
    settings = json.loads(config.read_text(encoding="utf-8"))
    value = settings.get("root") if isinstance(settings, dict) else None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"Expected an absolute root in {config}")
    home = Path(value)
    if not home.is_dir():
        raise ValueError(f"Configured data root unavailable: {home}")
    return home.resolve()


def configure(root: Path) -> Path:
    """Only explicitly configuring a home can create or change the preference."""
    home = data_root(root)
    home.mkdir(mode=0o700, exist_ok=True)
    for name in ("projects", "library", "datasets", "scratch"):
        directory = home / name
        if directory.is_symlink():
            raise ValueError(f"Expected a local directory: {directory}")
        directory.mkdir(mode=0o700, exist_ok=True)
    config = _config_file()
    config.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with NamedTemporaryFile("w", dir=config.parent, encoding="utf-8", delete=False) as tmp:
        json.dump({"root": str(home)}, tmp)
        tmp.write("\n")
    Path(tmp.name).replace(config)
    return home
