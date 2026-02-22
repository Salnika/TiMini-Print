from __future__ import annotations

import importlib.util
import unittest

from timiniprint.app import gui_actions
from timiniprint.app.gui_state import GuiRuntimeState


class GuiModularizationTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("_tkinter"), "tkinter unavailable in test runtime")
    def test_public_gui_import_remains_available(self) -> None:
        from timiniprint.app.gui import TiMiniPrintGUI

        self.assertTrue(callable(TiMiniPrintGUI))

    def test_runtime_state_defaults(self) -> None:
        runtime = GuiRuntimeState()
        self.assertFalse(runtime.connecting)
        self.assertIsNone(runtime.paper_motion_action)
        self.assertIsNone(runtime.paper_motion_job)
        self.assertFalse(runtime.paper_motion_busy)
        self.assertFalse(runtime.layout_ready)

    def test_normalized_width_helper(self) -> None:
        self.assertEqual(gui_actions._normalized_width(384), 384)
        self.assertEqual(gui_actions._normalized_width(389), 384)


if __name__ == "__main__":
    unittest.main()
