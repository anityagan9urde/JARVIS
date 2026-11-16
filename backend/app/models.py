"""Model files, fetched through the outbound gateway and verified against pinned checksums.

backend/model_manifest.json lists every file JARVIS may download: its URL,
size and SHA-256, plus the hosts that download may touch. Those hosts are
allowed only while the download runs.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath

import httpx

from . import egress, paths

MANIFEST_PATH = Path(__file__).resolve().parents[1] / "model_manifest.json"
NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{0,63}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CHUNK = 1 << 20


class ModelError(Exception):
    pass


def manifest() -> dict:
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ModelError(f"The model manifest cannot be read: {exc}") from exc


def directory(name: str) -> Path:
    if not isinstance(name, str) or not NAME.match(name):
        raise ModelError(f"Unknown model: {name!r}")
    root = os.environ.get("JARVIS_MODELS_DIR")
    base = Path(root) if root else paths.subdir("models")
    folder = base / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _files(name: str, listing: dict) -> tuple[list[dict], list[str]]:
    if not isinstance(name, str) or name not in listing:
        raise ModelError(f"Unknown model: {name!r}")
    model = listing[name]
    files = model.get("files") or []
    for item in files:
        relative = str(item.get("path") or "")
        parts = PurePosixPath(relative.replace("\\", "/")).parts
        if not relative or ".." in parts or relative.startswith(("/", "\\")) or ":" in relative:
            raise ModelError(f"Unsafe file path in the manifest for {name}")
        if not isinstance(item.get("sha256"), str) or not SHA256.match(item["sha256"]):
            raise ModelError(f"{name}/{relative} has no pinned checksum")
    return files, [str(host).lower() for host in model.get("hosts") or []]


def _marker(file: Path) -> Path:
    return file.with_name(file.name + ".ok")


def _hash(file: Path) -> str:
    digest = hashlib.sha256()
    with file.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _verified(file: Path, item: dict) -> bool:
    """True when the file on disk is the pinned file. Re-hashes only if it changed since last verified."""
    if not file.is_file():
        return False
    stat = file.stat()
    try:
        seen = json.loads(_marker(file).read_text(encoding="utf-8"))
        if seen == {"sha256": item["sha256"], "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}:
            return True
    except (OSError, ValueError):
        pass
    if _hash(file) != item["sha256"]:
        return False
    _marker(file).write_text(json.dumps({"sha256": item["sha256"], "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}), encoding="utf-8")
    return True


def present(name: str, manifest: dict | None = None) -> bool:
    try:
        files, _ = _files(name, manifest if manifest is not None else globals()["manifest"]())
        folder = directory(name)
    except ModelError:
        return False
    return all(_verified(folder / item["path"], item) for item in files)


async def _download(client: httpx.AsyncClient, item: dict, target: Path) -> None:
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    try:
        async with client.stream("GET", item["url"]) as response:
            response.raise_for_status()
            with part.open("wb") as handle:
                async for chunk in response.aiter_bytes(CHUNK):
                    handle.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
        if item.get("size") and size != item["size"]:
            raise ModelError(f"{target.name} is {size} bytes, expected {item['size']}")
        if digest.hexdigest() != item["sha256"]:
            raise ModelError(f"{target.name} failed its checksum and was discarded")
        _marker(target).unlink(missing_ok=True)
        os.replace(part, target)
    except (httpx.HTTPError, egress.EgressBlocked, OSError) as exc:
        raise ModelError(f"Could not download {target.name}: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)


async def ensure(name: str, *, client=egress.client, manifest: dict | None = None) -> Path:
    """Return the model's folder, downloading and verifying any file that is missing or changed."""
    files, hosts = _files(name, manifest if manifest is not None else globals()["manifest"]())
    folder = directory(name)
    missing = [item for item in files if not _verified(folder / item["path"], item)]
    if not missing:
        return folder
    for item in missing:
        (folder / item["path"]).unlink(missing_ok=True)
        _marker(folder / item["path"]).unlink(missing_ok=True)
    added = [host for host in hosts if host not in egress.ALLOWED_HOSTS]
    for host in added:
        egress.allow(host)
    try:
        async with client(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=True) as session:
            for item in missing:
                await _download(session, item, folder / item["path"])
                if not _verified(folder / item["path"], item):
                    raise ModelError(f"{item['path']} failed its checksum after download")
    finally:
        for host in added:
            egress.ALLOWED_HOSTS.discard(host)
    return folder


def path(name: str) -> Path:
    """Blocking form of ensure(), for code that runs in a worker thread."""
    if present(name):
        return directory(name)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(ensure(name))
    raise ModelError(f"The {name} model is not downloaded yet")
