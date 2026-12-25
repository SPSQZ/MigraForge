"""Second sample Python module exercising requests and Pillow."""

import io

import requests
from PIL import Image


def fetch_and_resize_thumbnail(url: str, size: tuple[int, int] = (128, 128)) -> bytes:
    response = requests.get(url, timeout=10)
    response.raise_for_status()

    img = Image.open(io.BytesIO(response.content))
    img = img.convert("RGB")
    img.thumbnail(size)

    output = io.BytesIO()
    img.save(output, format="PNG")
    return output.getvalue()
