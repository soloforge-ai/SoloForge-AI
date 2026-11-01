from pathlib import Path

from .config import (
    PROJECT_ROOT,
    SCAN_FOLDERS,
    IGNORE_FOLDERS,
    IGNORE_PATH_PREFIXES,
    SUPPORTED_EXTENSIONS,
)


class ProjectScanner:
    def scan(self, exclude_paths=()) -> list[Path]:
        files: list[Path] = []

        for folder in SCAN_FOLDERS:
            root = PROJECT_ROOT / folder

            if not root.exists():
                continue

            for file in root.rglob("*"):

                if file.is_symlink() or any(file.resolve().is_relative_to(Path(p).resolve()) for p in exclude_paths):
                    continue
                if file.name.startswith(".") or file.name.lower() in {"credentials.json", "secrets.json"}:
                    continue
                if not file.is_file():
                    continue

                if file.suffix not in SUPPORTED_EXTENSIONS:
                    continue

                if any(part in IGNORE_FOLDERS for part in file.parts):
                    continue

                relative = file.relative_to(PROJECT_ROOT).as_posix()
                if any(
                    relative == prefix or relative.startswith(f"{prefix}/")
                    for prefix in IGNORE_PATH_PREFIXES
                ):
                    continue

                files.append(file)

        return sorted(files)