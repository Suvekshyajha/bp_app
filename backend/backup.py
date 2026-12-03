"""Copy the three SQLite databases and the kept originals into a dated folder.

From the repository root:  .\\backup.ps1
Safe while the app runs (SQLite's own backup call). Keys and .env files are NOT
copied: save CHAT_ENCRYPTION_KEYS separately, or the backup cannot be read.
"""

import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parent


def _new_folder(destination: Path) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder = destination / stamp
    number = 1

    while folder.exists():
        number += 1
        folder = destination / f"{stamp}_{number}"

    folder.mkdir(parents=True)
    return folder


def backup(destination: Path, databases: list[Path], originals: Path) -> Path:
    """Returns the new folder. A database keeps its service's folder name."""

    folder = _new_folder(Path(destination))

    # Databases first: an original added meanwhile is then extra, never missing
    for database in map(Path, databases):
        if not database.is_file():
            print(f"{database.parent.name}/{database.name} not found, skipped")
            continue

        target = folder / database.parent.name / database.name
        target.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(database)
        copy = sqlite3.connect(target)

        try:
            source.backup(copy)
        finally:
            copy.close()
            source.close()

        print(f"copied {database.parent.name}/{database.name}")

    if Path(originals).is_dir():
        shutil.copytree(originals, folder / "originals", ignore=shutil.ignore_patterns("*.part"))
        print("copied originals")
    else:
        print("no originals folder, skipped")

    return folder


def _setting(service: str, name: str, default: str) -> Path:
    """A path as the service itself reads it: its .env, relative to its folder."""

    from dotenv import dotenv_values

    folder = BACKEND / service
    value = os.getenv(name) or dotenv_values(folder / ".env").get(name) or default
    return folder / value  # an absolute value replaces the folder


def main() -> None:
    databases = [
        _setting("orchestrator", "ORCH_DB_PATH", "chat.db"),
        _setting("retriever", "CHAT_DB_PATH", "chat.db"),
        _setting("ingestion", "INGEST_DB_PATH", "ingest.db"),
    ]
    made = backup(BACKEND.parent / "backups", databases, _setting("ingestion", "ORIGINALS_DIR", "data/originals"))
    print(f"Backup written to {made}")
    print("Save CHAT_ENCRYPTION_KEYS separately: without it this backup cannot be read.")


if __name__ == "__main__":
    main()
