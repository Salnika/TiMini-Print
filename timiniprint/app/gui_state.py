from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class GuiRuntimeState:
    connecting: bool = False
    paper_motion_action: Optional[str] = None
    paper_motion_job: Optional[Any] = None
    paper_motion_busy: bool = False
    layout_ready: bool = False
