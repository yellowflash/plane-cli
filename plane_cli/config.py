"""Configuration loading from ~/.plane.yaml"""

from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass

import yaml


@dataclass
class PlaneConfig:
    api_key: str
    base_url: str = "https://api.plane.so"
    workspace: str | None = None
    project: str | None = None


def load_config(config_path: Path | None = None) -> PlaneConfig:
    """Load configuration from ~/.plane.yaml"""
    if config_path is None:
        config_path = Path.home() / ".plane.yaml"

    if not config_path.exists():
        raise FileNotFoundError(
            f"Config file not found: {config_path}\n"
            "Create ~/.plane.yaml with:\n"
            "  api_key: your_api_key\n"
            "  base_url: https://api.plane.so  # optional\n"
            "  workspace: your_workspace_slug  # optional default\n"
            "  project: your_project_id        # optional default"
        )

    with open(config_path) as f:
        data = yaml.safe_load(f)

    if not data or "api_key" not in data:
        raise ValueError("Config file must contain 'api_key'")

    return PlaneConfig(
        api_key=data["api_key"],
        base_url=data.get("base_url", "https://api.plane.so"),
        workspace=data.get("workspace"),
        project=data.get("project"),
    )
