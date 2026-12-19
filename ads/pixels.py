"""Pixel access for the Pillow versions shipped with Studio and ComfyUI."""


def pixels(image):
    flattened = getattr(image, "get_flattened_data", None)
    return flattened() if flattened is not None else image.getdata()
