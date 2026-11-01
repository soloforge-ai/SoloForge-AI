from dataclasses import dataclass, field

@dataclass(slots=True)
class ProjectIntelligence:

    feature_evidence: dict[str, dict] = field(default_factory=dict)

    # Deprecated compatibility fields: never populated by source-only scans.
    completed_features: list[str] = field(default_factory=list)

    in_progress_features: list[str] = field(default_factory=list)

    missing_features: list[str] = field(default_factory=list)

    duplicate_files: list[str] = field(default_factory=list)

    orphan_files: list[str] = field(default_factory=list)

    recommendations: list[str] = field(default_factory=list)