"""Developer tool: download model files once, record their size and SHA-256 in the manifest.

Usage: python scripts/pin-models.py <download-folder>

Run this only when adding or updating a model. It trusts what it downloads at
that moment; from then on JARVIS refuses any file that does not match.
"""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WHISPER = "https://huggingface.co/Systran/faster-whisper-small.en/resolve/d1d751a5f8271d482d14ca55d9e2deeebbae577f/"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"

SPEC = {
    "whisper-small-en": {
        "hosts": ["huggingface.co"],
        "files": {name: WHISPER + name for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")},
    },
    "kokoro-v1": {
        "hosts": ["github.com"],
        "files": {"kokoro-v1.0.onnx": KOKORO + "kokoro-v1.0.onnx", "voices-v1.0.bin": KOKORO + "voices-v1.0.bin"},
    },
    "hand-landmarker": {
        "hosts": ["storage.googleapis.com"],
        "files": {"hand_landmarker.task": "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"},
    },
}


def fetch(url: str, target: Path) -> tuple[str, int, set[str]]:
    hosts: set[str] = set()

    class Tracker(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            hosts.add(urllib.request.urlparse(newurl).hostname)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(Tracker)
    digest = hashlib.sha256()
    size = 0
    target.parent.mkdir(parents=True, exist_ok=True)
    with opener.open(urllib.request.Request(url, headers={"User-Agent": "jarvis-model-pin"}), timeout=120) as response, target.open("wb") as handle:
        while chunk := response.read(1 << 20):
            handle.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size, hosts


def main() -> int:
    folder = Path(sys.argv[1])
    manifest = {}
    for name, model in SPEC.items():
        hosts = set(model["hosts"])
        files = []
        for relative, url in model["files"].items():
            sha, size, seen = fetch(url, folder / name / relative)
            hosts |= {host for host in seen if host}
            files.append({"path": relative, "url": url, "sha256": sha, "size": size})
            print(f"{name}/{relative}: {size} bytes {sha[:16]}...", flush=True)
        manifest[name] = {"hosts": sorted(hosts), "files": files}
    (ROOT / "backend" / "model_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("manifest written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
