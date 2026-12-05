"""Download every model in backend/model_manifest.json and check each file's SHA-256.

Usage: python scripts/fetch-models.py [data-folder]

The setup script runs this so JARVIS has everything before its first launch.
Without a folder it uses the one the desktop app uses, %APPDATA%\\jarvis\\data.
Files already present and correct are skipped, so it is safe to run again.
"""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    folder = sys.argv[1] if len(sys.argv) > 1 else str(Path(os.environ["APPDATA"]) / "jarvis" / "data")
    os.environ.setdefault("JARVIS_DATA_DIR", folder)
    sys.path.insert(0, str(ROOT / "backend"))
    from app import models

    failed = []
    for name, entry in models.manifest().items():
        size = sum(item["size"] for item in entry["files"]) / 1e6
        if models.present(name):
            print(f"  ok        {name} ({size:.0f} MB, already here)")
            continue
        print(f"  download  {name} ({size:.0f} MB) ...", flush=True)
        try:
            asyncio.run(models.ensure(name))
            print(f"  ok        {name}")
        except models.ModelError as exc:
            print(f"  FAILED    {name}: {exc}")
            failed.append(name)
    print(f"Models are in {models.directory('kokoro-v1').parent}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
