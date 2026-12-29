"""Backend configuration helpers."""

import os
from pathlib import Path

IMAGE_DIRECTORY = Path(os.getenv("IMAGE_DIRECTORY", "/images"))
LOG_DIRECTORY = Path(os.getenv("LOG_DIRECTORY", "/logs"))
