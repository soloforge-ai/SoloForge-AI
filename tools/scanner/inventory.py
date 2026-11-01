from pathlib import Path

from .models.inventory_item import InventoryItem
from .parsers.dart_parser import DartParser
from .config import PROJECT_ROOT


class InventoryBuilder:

    CATEGORY_MAP = {
        "models": "Model",
        "services": "Service",
        "repositories": "Repository",
        "widgets": "Widget",
        "pages": "Page",
        "engine": "Engine",
        "ai": "AI",
        "datasources": "Datasource",
        "docs": "Documentation",
        "rules": "Rule",
        "feed_processor": "FeedProcessor",
        "backend": "Backend",
        "tools": "Tool",
    }

    LANGUAGE_MAP = {
        ".dart": "Dart",
        ".py": "Python",
        ".json": "JSON",
        ".md": "Markdown",
    }

    def build(self, files: list[Path], root: Path = PROJECT_ROOT) -> list[InventoryItem]:

        inventory: list[InventoryItem] = []

        parser = DartParser()

        for file in files:

            item = InventoryItem(
                path=file.resolve().relative_to(root.resolve()).as_posix(),
                name=file.name,
                extension=file.suffix,
                language=self._language(file),
                category=self._category(file.relative_to(root)),
            )

            if file.suffix == ".dart":
                try:
                    parser.parse(file, item)
                    item.parser_coverage = "DART_REGEX_PARTIAL"
                    item.evidence_state = "DETECTED"
                    item.verification_state = "NOT_VERIFIED"
                except (OSError, UnicodeError):
                    item.parser_coverage = "READ_ERROR"

            inventory.append(item)

        return inventory

    def _language(self, file: Path) -> str:
        return self.LANGUAGE_MAP.get(file.suffix, "Unknown")

    def _category(self, file: Path) -> str:

        parts = [p.lower() for p in file.parts]

        for part in parts:

            if part in self.CATEGORY_MAP:
                return self.CATEGORY_MAP[part]

        return "Other"