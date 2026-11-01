from pathlib import Path


class StatusWriter:
    def write(self, inventory, output: Path):
        lines = ["# SoloForge AI Source Evidence", "",
                 "Source observation only. Tests, CI, runtime and owner status are not collected.",
                 "DETECTED = parsed source; UNKNOWN = unsupported/incomplete coverage; "
                 "NOT_VERIFIED = functional verification unavailable.", ""]
        for state in ("DETECTED", "UNKNOWN", "NOT_VERIFIED"):
            lines.extend([f"## {state}", ""])
            lines.extend(f"- {item.path} (parser: {item.parser_coverage}; verification: {item.verification_state})"
                         for item in inventory if item.evidence_state == state)
            lines.append("")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("\n".join(lines), encoding="utf-8")
