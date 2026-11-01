from collections import Counter

from ..models.project_intelligence import ProjectIntelligence


FEATURE_RULES = {
    "AI Content Generator": [
        "forge_page.dart",
        "content_engine.dart",
    ],
    "Image Generator": [
        "image_engine.dart",
        "image_test_page.dart",
    ],
    "Affiliate Catalog": [
        "catalog_service.dart",
        "affiliate_repository.dart",
    ],
    "Character System": [
        "character_engine.dart",
        "character_loader.dart",
    ],
    "Creative System": [
        "creative_engine.dart",
        "creative_loader.dart",
    ],
    "Scene System": [
        "scene_engine.dart",
        "scene_loader.dart",
    ],
    "Authentication": [
        "login_page.dart",
        "auth_service.dart",
        "owner_v2.py",
        "owner_v2_session_service.dart",
        "soloforge_session_service.dart",
    ],
    "Settings": [
        "settings_page.dart",
    ],
    "History": [
        "history_page.dart",
    ],
    "Export": [
        "export_service.dart",
        "content_job_service.dart",
    ],
}


IGNORE_DUPLICATES = {
    "__init__.py",
    "config.py",
    "README.md",
    "LICENSE",
    "PROJECT_INDEX.md",
}


class ProjectIntelligenceBuilder:

    def build(self, inventory):

        intelligence = ProjectIntelligence()

        # File paths are discovery hints only, never evidence of absence/completion.
        for feature, hints in FEATURE_RULES.items():
            evidence = [item.path for item in inventory if item.name in hints]
            intelligence.feature_evidence[feature] = {
                "state": "NOT_VERIFIED" if evidence else "UNKNOWN",
                "evidence_paths": sorted(evidence),
                "basis": "Path hints only; functional verification not collected.",
            }

        # ----------------------------
        # Duplicate filenames
        # ----------------------------

        counter = Counter(
            item.name
            for item in inventory
        )

        intelligence.duplicate_files = sorted([
            name
            for name, count in counter.items()
            if (
                count > 1
                and name not in IGNORE_DUPLICATES
            )
        ])

        # ----------------------------
        # Possible Orphan Files
        # ----------------------------

        for item in inventory:

            if item.extension != ".dart":
                continue

            if item.category in (
                "Documentation",
                "Model",
            ):
                continue

            # มีคนเรียกใช้
            if item.used_by:
                continue

            # ไฟล์นี้เรียกไฟล์อื่น
            if item.dependencies:
                continue

            intelligence.orphan_files.append(
                item.path.replace("\\", "/")
            )

        # ----------------------------
        # Recommendations
        # ----------------------------

        if intelligence.duplicate_files:

            intelligence.recommendations.append(
                "Inspect same-name candidates; names alone do not prove duplicated logic."
            )

        if intelligence.orphan_files:

            intelligence.recommendations.append(
                "Inspect unreferenced candidates; partial static coverage does not prove dead code."
            )

        return intelligence