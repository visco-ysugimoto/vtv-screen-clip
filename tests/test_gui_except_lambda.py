"""GUI の after 用 lambda が except 変数を遅延参照しないことの確認。"""

from __future__ import annotations

import unittest


class ExceptLambdaTests(unittest.TestCase):
    def test_broken_pattern_raises_after_except_block(self) -> None:
        handlers: list = []
        try:
            raise LookupError("グレーの表示領域が見つかりません。")
        except LookupError as error:
            handlers.append(lambda: str(error))
        with self.assertRaises(NameError):
            handlers[0]()

    def test_fixed_pattern_returns_message_after_except_block(self) -> None:
        handlers: list = []
        try:
            raise LookupError("グレーの表示領域が見つかりません。")
        except LookupError as error:
            message = str(error)
            handlers.append(lambda message=message: message)
        self.assertEqual(handlers[0](), "グレーの表示領域が見つかりません。")


if __name__ == "__main__":
    unittest.main()