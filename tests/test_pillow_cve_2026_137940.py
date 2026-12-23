"""Regression coverage for Pillow CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9)."""

import unittest

from PIL import Image, ImageMath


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
