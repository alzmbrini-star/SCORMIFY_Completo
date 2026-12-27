"""Single-request Gemini image generation for the text Editor."""
from __future__ import annotations

import base64
import os

import httpx


EDITOR_IMAGE_MODEL = "gemini-3-pro-image"
EDITOR_IMAGE_SIZE = "1K"
_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


class EditorImageError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _image_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(retries=0),
        timeout=httpx.Timeout(120.0, connect=10.0),
        follow_redirects=False,
    )


def _extract_final_image(payload: dict) -> bytes:
    images = []
    for candidate in payload.get("candidates", []):
        if candidate.get("finishReason") not in (None, "STOP"):
            continue
        for part in candidate.get("content", {}).get("parts", []):
            if part.get("thought"):
                continue
            inline = part.get("inlineData", {})
            if inline.get("mimeType") in _IMAGE_MIME_TYPES and inline.get("data"):
                images.append(inline["data"])
    if len(images) != 1:
        raise EditorImageError(
            502, "O Gemini não retornou uma única imagem final. O pedido não foi repetido."
        )
    return base64.b64decode(images[0], validate=True)


async def generate_editor_image(prompt: str, *, aspect_ratio: str = "1:1", references=()) -> bytes:
    prompt = prompt.strip()
    if not 3 <= len(prompt) <= 4000:
        raise EditorImageError(422, "Descreva a imagem em 3 a 4.000 caracteres.")
    if len(references) > 3 or any(not isinstance(data, bytes) or not data or len(data) > 400_000
                                 or not data.startswith(b"\xff\xd8") for _, data in references):
        raise EditorImageError(422, "Referência ilustrada inválida; nenhum pedido foi enviado.")
    parts = [{"text": f"Gere exatamente uma imagem final com esta descrição:\n{prompt}"}]
    for label, data in references:
        parts += [{"text": label}, {"inlineData": {"mimeType": "image/jpeg",
                                                   "data": base64.b64encode(data).decode("ascii")}}]

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise EditorImageError(503, "A geração de imagens do Gemini não está configurada.")

    try:
        async with _image_client() as client:
            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{EDITOR_IMAGE_MODEL}:generateContent",
                headers={"x-goog-api-key": api_key},
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {
                        "candidateCount": 1,
                        "responseModalities": ["TEXT", "IMAGE"],
                        "imageConfig": {"imageSize": EDITOR_IMAGE_SIZE, "aspectRatio": aspect_ratio},
                    },
                },
            )
    except httpx.TimeoutException:
        raise EditorImageError(
            504, "Não foi possível confirmar o resultado a tempo. O pedido não foi repetido."
        ) from None
    except httpx.RequestError:
        raise EditorImageError(
            502, "Não foi possível confirmar o resultado com o Gemini. O pedido não foi repetido."
        ) from None

    if response.status_code == 429:
        raise EditorImageError(429, "O Gemini atingiu o limite de uso. O pedido não foi repetido.")
    if response.status_code in (401, 403):
        raise EditorImageError(503, "O Gemini recusou a credencial da integração. O pedido não foi repetido.")
    if not response.is_success:
        raise EditorImageError(502, "O Gemini não concluiu o pedido. O pedido não foi repetido.")

    try:
        return _extract_final_image(response.json())
    except (AttributeError, TypeError, ValueError):
        raise EditorImageError(
            502, "O Gemini enviou uma resposta inválida. O pedido não foi repetido."
        ) from None
