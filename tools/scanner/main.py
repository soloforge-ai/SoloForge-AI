import argparse
import json
import os
import tempfile
from pathlib import Path

from .config import PROJECT_ROOT
from .provenance import snapshot

from .inventory import InventoryBuilder
from .scanner import ProjectScanner

from .builders.dependency_builder import DependencyBuilder
from .builders.project_intelligence_builder import (
    ProjectIntelligenceBuilder,
)
from .builders.reverse_dependency_builder import (
    ReverseDependencyBuilder,
)

from .writers.json_writer import JsonWriter
from .writers.status_writer import StatusWriter
from .writers.project_map_writer import ProjectMapWriter
from .writers.project_intelligence_writer import (
    ProjectIntelligenceWriter,
)

from .writers.roadmap_writer import RoadmapWriter
from .writers.current_sprint_writer import (
    CurrentSprintWriter,
)
from .writers.project_index_writer import (
    ProjectIndexWriter,
)
from .writers.architecture_writer import (
    ArchitectureWriter,
)


def validate_output(path: Path, report_names) -> Path:
    # Check lexical components before resolve: resolving first hides symlinks.
    absolute = path.absolute()
    if any(component.is_symlink() for component in (absolute, *absolute.parents)):
        raise ValueError("Refusing symlink output directory components.")
    resolved = absolute.resolve()
    root = PROJECT_ROOT.resolve()
    allowed = root / "tools/scanner/output"
    if resolved.is_relative_to(root) and not resolved.is_relative_to(allowed):
        raise ValueError("Inside the repository, output must be under tools/scanner/output.")
    if any((resolved / name).is_symlink() for name in report_names):
        raise ValueError("Refusing symlink report targets.")
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description="Source evidence scanner; no functional readiness claims.")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "tools/scanner/output")
    args = parser.parse_args(argv)
    report_names = ("project_inventory.json", "PROJECT_STATUS.md", "PROJECT_MAP.md",
                    "PROJECT_INTELLIGENCE.md", "IMPLEMENTATION_ROADMAP.md", "IMPLEMENTATION_STATUS.md",
                    "PROJECT_INDEX.md", "ARCHITECTURE.md", "SNAPSHOT.json")
    try:
        output_dir = validate_output(args.output_dir, report_names)
    except ValueError as exc:
        parser.error(str(exc))


    print("=" * 60)
    print("SoloForge AI Project Scanner")
    print("=" * 60)

    scanner = ProjectScanner()

    files = scanner.scan(exclude_paths=(output_dir,))

    print(f"Scanning... {len(files)} files")

    inventory = InventoryBuilder().build(
        files,
    )

    inventory = DependencyBuilder().build(
        inventory,
    )

    inventory = ReverseDependencyBuilder().build(
        inventory,
    )

    intelligence = ProjectIntelligenceBuilder().build(
        inventory,
    )

    provenance = snapshot(PROJECT_ROOT, inventory)
    # Writers cannot touch the previous report set. TemporaryDirectory owns only
    # this execution's staging files; existing output contents are never deleted.
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".scanner-stage-", dir=output_dir.parent) as temp:
        stage = Path(temp)
        (stage / "SNAPSHOT.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")

        JsonWriter().write(
            inventory,
            stage / "project_inventory.json",
            provenance,
        )

        StatusWriter().write(
            inventory,
            stage / "PROJECT_STATUS.md",
        )

        ProjectMapWriter().write(
            inventory,
            stage / "PROJECT_MAP.md",
        )

        ProjectIntelligenceWriter().write(
            intelligence,
            stage / "PROJECT_INTELLIGENCE.md",
        )

        # Scanner-generated implementation suggestions belong with other
        # observational scanner output. Human-approved product direction lives in
        # docs/ROADMAP.md and must never be overwritten by Project Scanner.
        RoadmapWriter().write(
            intelligence,
            stage / "IMPLEMENTATION_ROADMAP.md",
        )

        # Scanner-generated implementation report.
        # Human-approved current development state lives in
        # docs/CURRENT_SPRINT.md and must never be overwritten here.
        CurrentSprintWriter().write(
            inventory,
            stage / "IMPLEMENTATION_STATUS.md",
        )

        ProjectIndexWriter().write(
            inventory,
            stage / "PROJECT_INDEX.md",
        )

        ArchitectureWriter().write(
            inventory,
            stage / "ARCHITECTURE.md",
        )

        # Every Markdown artifact carries the same compact snapshot context.
        header = (f"\n> Source: {provenance['repository']} @ {provenance['commit_sha']}; "
                  f"branch={provenance['branch']}; dirty={provenance['dirty']}. "
                  "Coverage and exclusions: SNAPSHOT.json. Functional verification: NOT_VERIFIED.\n\n")
        for name in report_names:
            if name.endswith(".md"):
                path = stage / name
                path.write_text(header + path.read_text(encoding="utf-8"), encoding="utf-8")

        validate_output(args.output_dir, report_names)
        output_dir.mkdir(parents=True, exist_ok=True)
        # Invalidate before per-file publication. If publication fails, readers
        # must reject the mixed set; publish the complete snapshot marker last.
        invalid = stage / "invalid.json"
        invalid.write_text(json.dumps({"state": "INVALID", "reason": "Report publication incomplete"}), encoding="utf-8")
        os.replace(invalid, output_dir / "SNAPSHOT.json")
        for name in report_names:
            if name != "SNAPSHOT.json":
                os.replace(stage / name, output_dir / name)
        os.replace(stage / "SNAPSHOT.json", output_dir / "SNAPSHOT.json")

    print(f"Inventory Built : {len(inventory)}")
    print("JSON Generated : project_inventory.json")
    print("Documentation Generated.")
    print("Done.")


if __name__ == "__main__":
    main()
