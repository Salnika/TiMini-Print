"""Task card in receipt markup: creation date, task name, description, due date to fill in, notes box."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

CREATED_LABEL = "Créée le"
DUE_LABEL = "Échéance :"
NOTES_LABEL = "Notes :"
DEFAULT_NOTES_HEIGHT_MM = 35
# Blank paper under the notes box, so tearing does not cut its bottom edge.
BOTTOM_MARGIN_MM = 10


def build_task_markup(
    title: str,
    created: datetime,
    due: Optional[str] = None,
    notes_height_mm: int = DEFAULT_NOTES_HEIGHT_MM,
    description: Optional[str] = None,
) -> str:
    title = " ".join(title.split())
    due_line = f"{DUE_LABEL} {due}" if due else f"{DUE_LABEL} ___"
    lines = [
        f"> {CREATED_LABEL} {created:%d/%m/%Y à %H:%M}",
        f"# {title}",
        "---",
    ]
    if description and description.strip():
        lines.extend(_literal_lines(description.strip()))
        lines.append("")
    lines.extend(
        [
            due_line,
            "",
            NOTES_LABEL,
            f"[box {notes_height_mm}]",
            f"[space {BOTTOM_MARGIN_MM}]",
        ]
    )
    return "\n".join(lines)


def _literal_lines(text: str) -> List[str]:
    # Escaped so that "# …", "a | b" or "___" typed in a description print as written.
    return ["\\" + line.strip() if line.strip() else "" for line in text.splitlines()]
