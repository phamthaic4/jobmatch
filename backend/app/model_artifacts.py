"""Pinned model artifacts. Standard-library only so Docker can fetch without ML packages."""

import argparse
import hashlib
import shutil
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

RELEASE_BASE = "https://github.com/phamthaic4/vietnamese-job-skill-ner/releases/download/v1.0.0"
RELEASE_FILES = {
    "model.onnx": "a0548653873512d3750033ea2d8089f3f6bf761d0d1f1b83ef3ed248d8ec06ed",
    "model.safetensors": "f047aea77ab031a4e8d826da8a379886b571d755156177daea9c888611557db2",
    "tokenizer.zip": "59c747474ae5e17eb7ef96d59e6867d3178f5a8ccfd3510e7fc5adbe245801a4",
}
TOKENIZER_MEMBERS = (
    "config.json", "tokenizer_config.json", "vocab.txt", "bpe.codes", "added_tokens.json",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_verified(name: str, directory: Path, release_base: str = RELEASE_BASE) -> Path:
    """Verify cached and downloaded bytes; never use an unverified partial artifact."""
    expected = RELEASE_FILES[name]  # only the pinned artifact names are accepted
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / name
    if destination.is_file() and sha256(destination) == expected:
        return destination
    partial = destination.with_suffix(destination.suffix + ".part")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{release_base}/{name}", timeout=120) as response, partial.open("wb") as handle:
                shutil.copyfileobj(response, handle, length=1024 * 1024)
            if sha256(partial) != expected:
                raise ValueError(f"SHA-256 mismatch for {name}; refusing the artifact")
            partial.replace(destination)
            return destination
        except (OSError, urllib.error.URLError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
        finally:
            partial.unlink(missing_ok=True)
    raise RuntimeError("artifact download did not complete")


def prepare_onnx_model(destination: Path, cache_dir: Path | None = None) -> None:
    """Produce exactly the six runtime files; never extract arbitrary ZIP paths."""
    with tempfile.TemporaryDirectory(prefix="jobmatch-artifacts-") as temporary:
        cache = cache_dir if cache_dir is not None else Path(temporary)
        weights = download_verified("model.onnx", cache)
        tokenizer = download_verified("tokenizer.zip", cache)
        destination.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(tokenizer) as archive:
            for name in TOKENIZER_MEMBERS:
                info = archive.getinfo(name)
                if info.file_size > 16 * 1024 * 1024:
                    raise ValueError(f"Unexpected tokenizer member size: {name}")
                (destination / name).write_bytes(archive.read(info))
        shutil.copyfile(weights, destination / "model.onnx")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--cache-dir", type=Path)
    arguments = parser.parse_args()
    prepare_onnx_model(arguments.destination, arguments.cache_dir)
    print("Pinned ONNX model and tokenizer verified and prepared.", flush=True)


if __name__ == "__main__":
    main()
