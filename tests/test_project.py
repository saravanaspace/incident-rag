from pathlib import Path

from incident_rag.paths import SOURCE_CACHE_DIR, VECTOR_STORE_DIR


def test_local_data_paths_are_under_project_data_directory() -> None:
    data_dir = Path(__file__).resolve().parents[1] / "data"

    assert SOURCE_CACHE_DIR == data_dir / "cache"
    assert VECTOR_STORE_DIR == data_dir / "chroma"
