from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros2_ws/src/amr_detector"))
from amr_detector.rgb_image import image_to_bgr


def message(encoding, values, step, width=1, height=1, big=0):
    return SimpleNamespace(encoding=encoding, data=bytes(values), width=width,
                           height=height, step=step, is_bigendian=big)


def test_rgb_conversion_honors_row_padding():
    image = image_to_bgr(message("rgb8", [1, 2, 3, 99, 4, 5, 6, 98], 4, height=2))
    assert image.tolist() == [[[3, 2, 1]], [[6, 5, 4]]]
    assert image.dtype == np.uint8 and image.flags.c_contiguous


@pytest.mark.parametrize(("encoding", "pixels", "expected"), [
    ("bgr8", [8, 4, 2], [8, 4, 2]),
    ("rgba8", [2, 4, 8, 0], [8, 4, 2]),
    ("bgra8", [8, 4, 2, 0], [8, 4, 2]),
    ("mono8", [8], [8, 8, 8]),
])
def test_standard_camera_encodings(encoding, pixels, expected):
    assert image_to_bgr(message(encoding, pixels, len(pixels))).tolist() == [[expected]]


def test_rgb16_respects_endianness_and_scales_channels():
    result = image_to_bgr(message("rgb16", [0, 0, 128, 0, 255, 255], 6, big=1))
    assert result.tolist() == [[[255, 128, 0]]]


@pytest.mark.parametrize("frame", [
    message("rgb8", [1, 2], 3),
    message("rgb8", [1, 2, 3, 4], 4, width=2),
    message("rgb8", [1, 2, 3, 4], 3),
    message("32FC1", [0, 0, 0, 0], 4),
])
def test_bad_image_fails_explicitly(frame):
    with pytest.raises(ValueError):
        image_to_bgr(frame)
