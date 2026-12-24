"""取得失敗時の案内メッセージ。"""

from __future__ import annotations

import unittest

from vtv_clip.capture_errors import (
    CAPTURE_BLOCKED_GUIDANCE,
    format_capture_blocked_message,
    window_display_name,
)


class CaptureErrorsTests(unittest.TestCase):
    def test_message_includes_window_name_and_guidance(self) -> None:
        msg = format_capture_blocked_message(["SumatraPDF", "Grok Bot"])
        self.assertIn("SumatraPDF", msg)
        self.assertIn("Grok Bot", msg)
        self.assertIn(CAPTURE_BLOCKED_GUIDANCE, msg)

    def test_message_without_names(self) -> None:
        msg = format_capture_blocked_message([])
        self.assertIn(CAPTURE_BLOCKED_GUIDANCE, msg)

    def test_display_name_fallback(self) -> None:
        self.assertEqual(window_display_name("", 42), "ウィンドウ (ID 42)")


if __name__ == "__main__":
    unittest.main()