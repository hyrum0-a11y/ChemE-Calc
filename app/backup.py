"""Copy the live SQLite database safely (works while the app is running).

On the server:
    cd /root/cheme-calc && docker compose exec web python -m app.backup /data/backup.db \\
      && docker compose cp web:/data/backup.db ~/cheme-backup-$(date +%F).db
"""

from __future__ import annotations

import sqlite3
import sys

from app.db import database_url


def main(dest: str) -> None:
    url = database_url()
    if not url.startswith("sqlite:///"):
        sys.exit("Backups here only handle SQLite; use your database's own tools.")
    src = sqlite3.connect(url.removeprefix("sqlite:///"))
    with sqlite3.connect(dest) as out:
        src.backup(out)
    src.close()
    print(f"Backed up to {dest}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/data/backup.db")
