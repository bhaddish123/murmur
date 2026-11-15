"""history.jsonl with retention and private file permissions (weakness #10).

`history_days` in config.json: 0 = off (nothing is written), -1 = keep forever, N = keep N days.
The file is always created/kept at mode 600 (only you can read it). Audio is never logged.
"""
import datetime
import json
import os


def keep_line(line: str, cutoff: datetime.datetime) -> bool:
    try:
        return datetime.datetime.fromisoformat(json.loads(line)["time"]) >= cutoff
    except Exception:
        return False  # malformed lines aren't worth keeping


def prune_lines(lines, now: datetime.datetime, days: int):
    """Pure: the lines that are still inside the retention window."""
    if days < 0:
        return list(lines)
    cutoff = now - datetime.timedelta(days=days)
    return [ln for ln in lines if ln.strip() and keep_line(ln, cutoff)]


def _private(path):
    if path.exists():
        os.chmod(path, 0o600)


def enforce(path, days, now=None):
    """Apply retention to the file on disk (atomic rewrite) and fix its permissions."""
    if not path.exists():
        return
    _private(path)
    if days < 0:
        return
    lines = path.read_text().splitlines(keepends=True)
    kept = prune_lines(lines, now or datetime.datetime.now(), days)
    if len(kept) != len(lines):
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.writelines(kept)
        os.replace(tmp, path)


def append(path, entry: dict, days: int):
    if days == 0:
        return False
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(entry) + "\n")
    _private(path)
    return True
