"""Placeholder for PIL.Image (browser build): defines the names reportlab touches at import time.
Opening an image raises, since the tankfound report draws no raster images."""


class Image:  # used by reportlab only in type annotations
    pass


def open(*a, **k):  # noqa: A001
    raise RuntimeError("Raster images are not available in the browser build (Pillow not installed)")
