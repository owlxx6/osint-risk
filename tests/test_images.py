import base64
import io

import httpx
import respx
from PIL import Image

from osint.config import Mode
from osint.http import Fetcher
from osint.mcp_server.tools.images import fetch_image
from osint.replay import ReplayStore


@respx.mock
async def test_fetch_image_resizes_to_jpeg(tmp_path) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (2000, 1000), "red").save(buffer, format="PNG")
    respx.get("https://example.org/big.png").mock(
        return_value=httpx.Response(200, content=buffer.getvalue())
    )
    fetcher = Fetcher(ReplayStore(tmp_path, Mode.LIVE), "test-agent")
    result = await fetch_image(fetcher, "https://example.org/big.png")
    await fetcher.aclose()
    image = Image.open(io.BytesIO(base64.b64decode(result.data_b64)))
    assert result.mime_type == "image/jpeg"
    assert image.format == "JPEG"
    assert image.size == (768, 384)
