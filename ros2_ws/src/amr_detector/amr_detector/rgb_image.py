"""Convert standard ROS camera encodings to the BGR array expected by YOLO."""

import numpy as np


ENCODINGS = {
    "mono8": (1, 1), "mono16": (1, 2),
    "rgb8": (3, 1), "rgb16": (3, 2),
    "bgr8": (3, 1), "bgr16": (3, 2),
    "rgba8": (4, 1), "rgba16": (4, 2),
    "bgra8": (4, 1), "bgra16": (4, 2),
}


def image_to_bgr(message):
    encoding = message.encoding.lower()
    if encoding not in ENCODINGS:
        raise ValueError(f"Unsupported camera encoding: {message.encoding}")
    channels, bytes_per_channel = ENCODINGS[encoding]
    width, height, step = message.width, message.height, message.step
    pixels_per_row = width * channels * bytes_per_channel
    if width <= 0 or height <= 0 or step < pixels_per_row:
        raise ValueError("Invalid camera image dimensions or row stride")
    payload = np.frombuffer(message.data, dtype=np.uint8)
    if payload.size != height * step:
        raise ValueError("Camera image byte count does not match row stride and height")

    pixels = np.ascontiguousarray(payload.reshape(height, step)[:, :pixels_per_row])
    if bytes_per_channel == 2:
        endian = ">" if message.is_bigendian else "<"
        pixels = np.rint(pixels.view(endian + "u2") / 257).astype(np.uint8)
    channels_view = pixels.reshape(height, width, channels)
    if channels == 1:
        return np.repeat(channels_view, 3, axis=2)
    bgr = channels_view[:, :, :3]
    if encoding.startswith("rgb"):
        bgr = bgr[:, :, ::-1]
    return np.ascontiguousarray(bgr)
