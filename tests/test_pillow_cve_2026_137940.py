"""Regression coverage for Pillow CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9)."""

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageMath

from game_vision_service import GameVisionError, encode_screenshot_for_vision, store_screenshots


class PillowImageMathOverflowRegressionTests(unittest.TestCase):
    def test_int32_min_divided_by_negative_one_does_not_crash(self):
        minimum = Image.new("I", (1, 1), -(2**31))
        negative_one = Image.new("I", (1, 1), -1)

        result = ImageMath.lambda_eval(
            lambda args: args["minimum"] / args["negative_one"],
            minimum=minimum,
            negative_one=negative_one,
        )

        self.assertEqual(result.getpixel((0, 0)), -(2**31))

    def test_game_vision_upload_rejects_tiff_before_pillow_decoding(self):
        with tempfile.TemporaryDirectory() as directory:
            tiff = Image.new("I", (1, 1), -(2**31))
            from io import BytesIO
            buffer = BytesIO()
            tiff.save(buffer, format="TIFF")
            with self.assertRaises(GameVisionError):
                store_screenshots([(buffer.getvalue(), "crafted.tiff")], directory)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_game_vision_vision_encoder_rejects_tiff_before_pixel_decode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "crafted.tiff"
            Image.new("I", (1, 1), -(2**31)).save(path, format="TIFF")
            with self.assertRaises(GameVisionError):
                encode_screenshot_for_vision(path)

    def test_int32_min_modulo_negative_one_does_not_crash(self):
        minimum = Image.new("I", (1, 1), -(2**31))
        negative_one = Image.new("I", (1, 1), -1)

        result = ImageMath.lambda_eval(
            lambda args: args["minimum"] % args["negative_one"],
            minimum=minimum,
            negative_one=negative_one,
        )

        self.assertEqual(result.getpixel((0, 0)), 0)


if __name__ == "__main__":
    unittest.main()
