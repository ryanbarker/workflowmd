from pathlib import Path

import pytest


@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def workflow_file(fixtures_dir: Path) -> Path:
    return fixtures_dir / "deploy.yaml"


@pytest.fixture
def metadata_file(fixtures_dir: Path) -> Path:
    return fixtures_dir / "deploy.docs.yaml"


@pytest.fixture
def write(tmp_path: Path):
    def _write(name: str, content: str) -> Path:
        path = tmp_path / name
        path.write_text(content)
        return path

    return _write
