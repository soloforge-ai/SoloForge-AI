from pathlib import Path


class ProjectIntelligenceWriter:
    def write(self, intelligence, output: Path):
        lines = ["# SoloForge AI Project Intelligence", "",
                 "Source evidence only; no tests, CI, runtime or owner approval inferred.",
                 "NOT_VERIFIED means evidence exists; UNKNOWN means insufficient evidence, not absence.", ""]
        for feature, evidence in intelligence.feature_evidence.items():
            lines.extend([f"## {feature}: {evidence['state']}", "", evidence['basis']])
            lines.extend(f"- {path}" for path in evidence["evidence_paths"])
            lines.append("")
        for label, values in (("Same-name candidates (not confirmed duplicates)", intelligence.duplicate_files),
                              ("Unreferenced candidates (partial coverage, not dead code)", intelligence.orphan_files),
                              ("Review notes (not an implementation backlog)", intelligence.recommendations)):
            lines.extend([f"## {label}", ""])
            lines.extend(f"- {value}" for value in values)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("\n".join(lines), encoding="utf-8")
