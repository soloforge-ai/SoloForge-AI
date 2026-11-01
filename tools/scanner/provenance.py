"""Local Git metadata only. Never emit raw remote URLs or local absolute paths."""
import re
import subprocess
from collections import Counter
from pathlib import Path

from .config import SCAN_FOLDERS, IGNORE_FOLDERS, IGNORE_PATH_PREFIXES, SUPPORTED_EXTENSIONS


def snapshot(root: Path, inventory) -> dict:
    def git(*args):
        try:
            result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                                    text=True, timeout=10, check=True)
            return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    # Refuse metadata inherited from a parent repository for an unrelated folder.
    top = git("rev-parse", "--show-toplevel")
    valid = top is not None and Path(top).resolve() == root.resolve()
    sha = git("rev-parse", "HEAD") if valid else None
    branch = git("symbolic-ref", "--quiet", "--short", "HEAD") if valid else None
    branch_state = "UNKNOWN"
    if branch:
        branch_state = branch
    elif valid:
        # rev-parse returns the literal HEAD only for a confirmed detached HEAD.
        if git("rev-parse", "--abbrev-ref", "HEAD") == "HEAD":
            branch_state = "DETACHED"
    status = git("status", "--porcelain", "--untracked-files=all") if valid else None
    remote = git("remote", "get-url", "origin") if valid else None
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?", remote or "")
    return {
        "repository": match.group(1) if match else "UNKNOWN",
        "commit_sha": sha if sha and re.fullmatch(r"[0-9a-f]{40,64}", sha) else "UNKNOWN",
        "branch": branch_state,
        "dirty": bool(status) if status is not None else "UNKNOWN",
        "scan_scope": list(SCAN_FOLDERS),
        "missing_scope_directories": [p for p in SCAN_FOLDERS if not (root / p).is_dir()],
        "excluded_directories": sorted(IGNORE_FOLDERS),
        "excluded_path_prefixes": sorted(IGNORE_PATH_PREFIXES),
        "included_extensions": sorted(SUPPORTED_EXTENSIONS),
        "parser_coverage": dict(Counter(i.parser_coverage for i in inventory)),
        "unsupported_file_categories": sorted({i.extension for i in inventory if i.parser_coverage == "UNSUPPORTED"}),
        "coverage_limit": "Dart regex only; Python/JSON/Markdown inventory only. Other extensions excluded. Static dependencies incomplete.",
        "verification": {"tests": "UNKNOWN", "ci": "UNKNOWN", "runtime": "UNKNOWN", "owner_status": "UNKNOWN"},
    }
