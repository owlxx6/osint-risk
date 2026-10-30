"""Outil fetch_image : image téléchargée, réduite et réencodée en JPEG pour Gemini."""

import base64
import io

from PIL import Image

from osint.http import Fetcher
from osint.models import ImageData

# Assez pour lire une scène de catastrophe, assez petit pour ménager le quota de tokens.
MAX_SIDE_PX = 768


async def fetch_image(fetcher: Fetcher, url: str) -> ImageData:
    response = await fetcher.get(url)
    image = Image.open(io.BytesIO(response.body)).convert("RGB")
    image.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=85)
    return ImageData(mime_type="image/jpeg", data_b64=base64.b64encode(output.getvalue()).decode())
