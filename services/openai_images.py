"""OpenAI Images API의 images.edit 한 번을 감싼다.

채팅 세션이 없다. 이미지 사이에 라벨 텍스트를 끼울 수 없으므로 이미지 순서
설명은 호출자가 프롬프트에 적는다. 결과는 Gemini 쪽과 같은 StepResponse다.
"""

from __future__ import annotations

import base64
import io
import logging

from PIL import Image

from services.engine import StepResponse

logger = logging.getLogger(__name__)

MODEL = "gpt-image-2.6-sunburst"
# 2026-11-30 시험 호출에서 1696x2544를 받아 그 크기로 돌려줬다.
SIZE = "1696x2544"
QUALITY = "high"
COMPLEXITY = "high"


def _png_file(image: Image.Image, index: int) -> tuple[str, bytes, str]:
    """픽셀만 새 이미지로 옮겨 저장한다. EXIF·ICC 같은 메타데이터를 올리지 않는다."""
    clean = Image.new(image.mode, image.size)
    clean.paste(image)
    buf = io.BytesIO()
    clean.save(buf, format="PNG")
    return (f"image_{index:02d}.png", buf.getvalue(), "image/png")


def _client():
    from openai import OpenAI

    from config.api_config import get_openai_api_key

    return OpenAI(api_key=get_openai_api_key())


def edit(images: list[Image.Image], prompt: str, client=None) -> StepResponse:
    """이미지들과 프롬프트로 한 장을 만든다. 이미지가 안 오면 images=[]로 돌려준다."""
    from openai import BadRequestError

    client = client or _client()
    try:
        response = client.images.edit(
            model=MODEL,
            image=[_png_file(im, i) for i, im in enumerate(images, start=1)],
            prompt=prompt,
            size=SIZE,
            quality=QUALITY,
            complexity=COMPLEXITY,
        )
    except BadRequestError as exc:
        # 안전 필터 차단은 Gemini의 차단 응답처럼 '이미지 없는 응답'으로 다룬다.
        # 그래야 호출자의 빈 응답 재요청과 no_image 기록이 같은 규칙으로 적용된다.
        if exc.code != "moderation_blocked":
            raise
        logger.warning("OpenAI 안전 필터가 요청을 막았습니다 (moderation_blocked).")
        return StepResponse(text="", images=[], usage={})

    generated = []
    for item in response.data or []:
        if getattr(item, "b64_json", None):
            generated.append(Image.open(io.BytesIO(base64.b64decode(item.b64_json))))
    if not generated:
        logger.warning("OpenAI 응답에 이미지가 없습니다.")

    usage = getattr(response, "usage", None)
    return StepResponse(
        text="",
        images=generated,
        usage={} if usage is None else {
            "prompt_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total_tokens,
        },
    )
