"""Offline program/v1 receipt relay. Authenticity is checked by the competition."""
import os
from pathlib import Path
import shutil


def main():
    source = Path(os.getenv("MAKEFUN_BOT_DIR", "/bot")) / "PREDICTED.json"
    if not source.is_file() or source.is_symlink() or not source.stat().st_size:
        raise SystemExit("Missing signed PREDICTED.json")
    output = Path(os.getenv("MAKEFUN_OUTPUT_DIR", "/output"))
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, output / source.name)


if __name__ == "__main__":
    main()
