"""The parser models are pinned: a missing or changed file stops the parser and the download."""

from __future__ import annotations

import hashlib
import importlib
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTENT = b"synthetic model"


@pytest.fixture
def model_files(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "parser"))
    return importlib.import_module("model_files")


@pytest.fixture
def fetcher(model_files: ModuleType) -> ModuleType:
    return importlib.import_module("fetch_models")


def pin_of(model_files: ModuleType, source: Path, content: bytes = CONTENT) -> object:
    digest = hashlib.sha256(content).hexdigest()
    return model_files.ModelFile("group/model.bin", source.as_uri(), digest)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "source.bin"
    path.write_bytes(CONTENT)
    return path


@pytest.mark.unit
def test_every_pin_names_a_fixed_revision_and_a_hash(model_files: ModuleType) -> None:
    pins = model_files.load_pins()
    assert len({pin.path for pin in pins}) == len(pins) > 0
    for pin in pins:
        assert re.fullmatch(r"[0-9a-f]{64}", pin.sha256)
        assert pin.url.startswith("https://")
        assert re.search(r"/resolve/(?:[0-9a-f]{40}|v\d+\.\d+\.\d+)/", pin.url)
        assert ".." not in Path(pin.path).parts and not Path(pin.path).is_absolute()


@pytest.mark.unit
def test_a_model_is_downloaded_once(
    model_files: ModuleType, fetcher: ModuleType, source: Path, tmp_path: Path
) -> None:
    pin = pin_of(model_files, source)
    assert fetcher.fetch(tmp_path / "models", pin) is True
    source.unlink()
    assert fetcher.fetch(tmp_path / "models", pin) is False
    model_files.check_models(tmp_path / "models", (pin,))


@pytest.mark.unit
def test_a_changed_download_is_never_kept(
    model_files: ModuleType, fetcher: ModuleType, source: Path, tmp_path: Path
) -> None:
    pin = pin_of(model_files, source, b"another model")
    with pytest.raises(model_files.ModelFileError, match="not the pinned file"):
        fetcher.fetch(tmp_path / "models", pin)
    assert [path for path in (tmp_path / "models").rglob("*") if path.is_file()] == []


@pytest.mark.unit
def test_a_changed_model_is_replaced(
    model_files: ModuleType, fetcher: ModuleType, source: Path, tmp_path: Path
) -> None:
    pin = pin_of(model_files, source)
    target = tmp_path / "models" / "group" / "model.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"changed")
    assert fetcher.fetch(tmp_path / "models", pin) is True
    assert target.read_bytes() == CONTENT


@pytest.mark.unit
@pytest.mark.parametrize("content", [None, b"changed"])
def test_the_parser_stops_on_a_missing_or_changed_model(
    model_files: ModuleType, source: Path, tmp_path: Path, content: bytes | None
) -> None:
    if content is not None:
        (tmp_path / "group").mkdir()
        (tmp_path / "group" / "model.bin").write_bytes(content)
    with pytest.raises(model_files.ModelFileError, match=r"group/model\.bin"):
        model_files.check_models(tmp_path, (pin_of(model_files, source),))


@pytest.mark.unit
def test_the_converter_checks_the_models_before_it_reads_the_document(
    model_files: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    converter = importlib.import_module("convert")
    monkeypatch.setattr(converter, "MODELS", str(tmp_path))
    monkeypatch.setattr(converter, "_convert", lambda _: pytest.fail("The document was read."))
    monkeypatch.setattr(converter.os, "dup2", lambda *_: None)
    with pytest.raises(model_files.ModelFileError):
        converter.main()


@pytest.mark.unit
def test_the_parser_image_is_pinned_and_every_package_has_a_hash() -> None:
    dockerfile = (ROOT / "deploy" / "parser" / "Dockerfile").read_text(encoding="utf-8")
    images = re.findall(r"^FROM (\S+)", dockerfile, flags=re.MULTILINE)
    assert images and all(re.search(r"@sha256:[0-9a-f]{64}$", image) for image in images)
    assert "--require-hashes" in dockerfile
    lock = (ROOT / "deploy" / "parser" / "requirements.lock").read_text(encoding="utf-8")
    entries = re.split(r"\n(?=[a-z0-9])", lock)[1:]
    assert entries and all("--hash=sha256:" in entry for entry in entries)
