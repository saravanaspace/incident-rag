"""Shared paths for local, non-versioned application data."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
SOURCE_CACHE_DIR = DATA_DIR / "cache"
VECTOR_STORE_DIR = DATA_DIR / "chroma"
ANSWER_CACHE_DIR = DATA_DIR / "answer-cache"
