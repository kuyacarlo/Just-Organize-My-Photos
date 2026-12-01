"""Load/save jomp.conf (INI) — folders, staging, colors, other."""

from __future__ import annotations

import configparser
import os
from pathlib import Path

DEFAULT_TAGS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "Space", "Enter"]

# Distinct tints for the 12 slot keys (readable on light/dark-ish buttons).
DEFAULT_COLORS = {
    "1": "#4A90A4",
    "2": "#5B8C5A",
    "3": "#C4A35A",
    "4": "#B85C38",
    "5": "#7B6B9B",
    "6": "#3D8B8B",
    "7": "#A65D7B",
    "8": "#6B8F71",
    "9": "#8B7355",
    "0": "#5C6B8A",
    "Space": "#9A7B4F",
    "Enter": "#4F7A9A",
    "Other": "#6A6A6A",
}

DEFAULT_STAGING_ROOT = os.path.expanduser("~/Desktop/.staging")


def config_path() -> Path:
    return Path.home() / ".config" / "potat-dev" / "jomp.conf"


def _parser() -> configparser.RawConfigParser:
    cfg = configparser.RawConfigParser()
    cfg.optionxform = str  # keep Space / Enter case
    return cfg


def _canon_tag(key: str) -> str:
    return next(
        (t for t in DEFAULT_TAGS + ["Other"] if t.lower() == key.lower()),
        key,
    )


def load_config() -> dict:
    path = config_path()
    cfg = _parser()
    data = {
        "last_source_dir": "",
        "staging_enabled": True,
        "staging_root": DEFAULT_STAGING_ROOT,
        "folders": {},
        "colors": dict(DEFAULT_COLORS),
        "other_path": "",
    }
    if not path.is_file():
        return data

    cfg.read(path)
    if cfg.has_section("General"):
        data["last_source_dir"] = cfg.get("General", "last_source_dir", fallback="")
        data["staging_enabled"] = cfg.getboolean(
            "General", "staging_enabled", fallback=True
        )
        data["staging_root"] = cfg.get(
            "General", "staging_root", fallback=DEFAULT_STAGING_ROOT
        )
    if cfg.has_section("folders"):
        data["folders"] = {
            _canon_tag(k): v for k, v in cfg.items("folders") if v
        }
    if cfg.has_section("colors"):
        for k, v in cfg.items("colors"):
            data["colors"][_canon_tag(k)] = v
    if cfg.has_section("other"):
        data["other_path"] = cfg.get("other", "path", fallback="")
    return data


def save_config(
    *,
    folders: dict,
    staging_enabled: bool,
    staging_root: str,
    last_source_dir: str = "",
    colors: dict | None = None,
    other_path: str = "",
) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    cfg = _parser()
    cfg["General"] = {
        "last_source_dir": last_source_dir or "",
        "staging_enabled": "true" if staging_enabled else "false",
        "staging_root": staging_root,
    }
    cfg["folders"] = {k: v for k, v in folders.items() if k != "Other" and v}
    cfg["colors"] = colors or DEFAULT_COLORS
    cfg["other"] = {"path": other_path or ""}
    with path.open("w") as f:
        cfg.write(f)


def slot_dirname(final_path: str, tag: str) -> str:
    """Folder name under staging_root for a bind."""
    if tag == "Other":
        return "_other"
    base = os.path.basename(final_path.rstrip(os.sep)) if final_path else ""
    return base or f"key_{tag}"
