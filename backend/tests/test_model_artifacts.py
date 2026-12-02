"""Artifact integrity and bounded ZIP extraction; fake bytes, no network/ML imports."""

import hashlib
import io
import urllib.error
import zipfile

import pytest

from app import model_artifacts as artifacts


@pytest.fixture
def release(monkeypatch):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as output:
        for name in artifacts.TOKENIZER_MEMBERS:
            output.writestr(name, f"fake {name}")
        output.writestr("../must-not-escape.txt", "not extracted")
        output.writestr("unneeded.txt", "not extracted")
    files = {"model.onnx": b"fake verified weights", "tokenizer.zip": archive.getvalue()}
    monkeypatch.setattr(artifacts, "RELEASE_FILES", {name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    calls = []

    def download(url, timeout):
        assert timeout == 120
        calls.append(url)
        return io.BytesIO(files[url.rsplit("/", 1)[-1]])

    monkeypatch.setattr(artifacts.urllib.request, "urlopen", download)
    return files, calls


def test_preparation_only_outputs_pinned_runtime_members(tmp_path, release):
    files, calls = release
    destination = tmp_path / "model"
    artifacts.prepare_onnx_model(destination, tmp_path / "cache")
    assert {path.name for path in destination.iterdir()} == {"model.onnx", *artifacts.TOKENIZER_MEMBERS}
    assert (destination / "model.onnx").read_bytes() == files["model.onnx"]
    assert not (tmp_path / "must-not-escape.txt").exists()
    assert len(calls) == 2


def test_validated_cache_is_reused_and_corrupt_cache_is_redownloaded(tmp_path, release):
    files, calls = release
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    assert artifacts.download_verified("model.onnx", tmp_path).read_bytes() == files["model.onnx"]
    assert calls == []
    (tmp_path / "model.onnx").write_bytes(b"corrupt")
    artifacts.download_verified("model.onnx", tmp_path)
    assert len(calls) == 1


def test_checksum_mismatch_fails_closed_and_removes_partial(tmp_path, release, monkeypatch):
    monkeypatch.setattr(artifacts.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b"tampered"))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        artifacts.download_verified("model.onnx", tmp_path)
    assert not (tmp_path / "model.onnx").exists()
    assert not (tmp_path / "model.onnx.part").exists()


def test_transient_download_failure_retries(tmp_path, release, monkeypatch):
    files, _ = release
    attempts = []

    def download(*args, **kwargs):
        attempts.append(1)
        if len(attempts) < 3:
            raise urllib.error.URLError("temporary network error")
        return io.BytesIO(files["model.onnx"])

    monkeypatch.setattr(artifacts.urllib.request, "urlopen", download)
    monkeypatch.setattr(artifacts.time, "sleep", lambda delay: None)
    assert artifacts.download_verified("model.onnx", tmp_path).read_bytes() == files["model.onnx"]
    assert len(attempts) == 3


def test_missing_tokenizer_member_fails_build(tmp_path, release, monkeypatch):
    files, _ = release
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w"):
        pass
    files["tokenizer.zip"] = empty.getvalue()
    monkeypatch.setitem(artifacts.RELEASE_FILES, "tokenizer.zip", hashlib.sha256(files["tokenizer.zip"]).hexdigest())
    with pytest.raises(KeyError):
        artifacts.prepare_onnx_model(tmp_path / "model")


def test_unknown_artifact_name_is_rejected_before_network(tmp_path, release):
    _, calls = release
    with pytest.raises(KeyError):
        artifacts.download_verified("../other", tmp_path)
    assert calls == []
