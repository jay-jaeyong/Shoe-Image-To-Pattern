"""새 모델 시험 호출 (실험 계획 Task 1, 유료).

세 호출을 한 번씩 보내 엔진 분기를 정한다.
  1) gemini-nano-banana-2.1 이 chats.create 세션으로 1K 이미지를 돌려주는가
  2) gemini-4-hydrogen 이 같은 세션 방식으로 Survey 스키마 JSON을 돌려주는가
  3) gpt-image-2.6-sunburst 가 1696x2544 크기를 받는가 (키가 없으면 건너뜀)

    uv run python scripts/experiments/direct_color_pattern/smoke_calls.py [gemini_image|gemini_survey|openai ...]
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402
from PIL import Image  # noqa: E402

from config.api_config import get_api_key  # noqa: E402
from config.gemini import SAFETY_SETTINGS  # noqa: E402
from scripts._common import describe_error  # noqa: E402

SHOE = ROOT / "inputs/photos/asics_gel_kayano_14"
GUIDE = ROOT / "inputs/guides/guideline_2x3.png"   # 시험 호출 당시의 틀


class SmokeCheckFailed(Exception):
    """시험 호출은 성공했지만 결과가 기대와 다르다. 메시지에는 크기만 담는다."""


def check_sizes(sizes: list[tuple[int, int]], expected: tuple[int, int]) -> None:
    """이미지가 없거나 크기가 기대와 다르면 실패다."""
    if not sizes:
        raise SmokeCheckFailed("이미지가 오지 않았습니다")
    if any(size != expected for size in sizes):
        raise SmokeCheckFailed(f"크기 {sizes}, 기대 {expected}")


def gemini_image() -> None:
    client = genai.Client(api_key=get_api_key())
    config = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=types.ImageConfig(image_size="1K", aspect_ratio="2:3"),
        safety_settings=SAFETY_SETTINGS,
        temperature=0,
        thinking_config=types.ThinkingConfig(thinking_level="HIGH"),
    )
    chat = client.chats.create(model="gemini-nano-banana-2.1", config=config)
    response = chat.send_message(["흰 배경 가운데에 빨간 원 하나만 그려줘."])
    images = [p.as_image() for p in response.parts or [] if not getattr(p, "thought", False) and not p.text]
    sizes = [Image.open(io.BytesIO(i.image_bytes)).size for i in images if i is not None]
    check_sizes(sizes, (848, 1264))
    print(f"[gemini_image] chats.create OK, 이미지 {len(sizes)}장, 크기 {sizes}")
    print(f"[gemini_image] usage {response.usage_metadata}")


def gemini_survey() -> None:
    from config.gemini import build_response_config
    from services.color_pattern import photo_input
    from services.color_pattern.prompts import PART_SURVEY_PROMPT
    from services.color_pattern.schema import Survey

    client = genai.Client(api_key=get_api_key())
    chat = client.chats.create(model="gemini-4-hydrogen")
    parts = photo_input.build_survey_parts(photo_input.resolve(SHOE), PART_SURVEY_PROMPT)
    response = chat.send_message(parts, config=build_response_config(["TEXT"], response_schema=Survey))
    text = "".join(p.text for p in response.parts or [] if p.text and not getattr(p, "thought", False))
    survey = Survey.model_validate_json(text)
    print(f"[gemini_survey] Survey 검증 OK, 부품 {len(survey.부품목록)}개, 표식 {len(survey.표식목록)}개")
    print(f"[gemini_survey] usage {response.usage_metadata}")


def openai_size() -> None:
    from services import openai_images

    result = openai_images.edit([Image.open(GUIDE).convert("RGB")], "이 틀의 안쪽을 옅은 회색으로 칠해줘.")
    sizes = [im.size for im in result.images]
    expected = tuple(int(v) for v in openai_images.SIZE.split("x"))
    check_sizes(sizes, expected)
    print(f"[openai] {openai_images.SIZE} 요청 OK, 받은 크기 {sizes}, usage {result.usage}")


CALLS = {"gemini_image": gemini_image, "gemini_survey": gemini_survey, "openai": openai_size}


def main(names: list[str]) -> int:
    failed = 0
    for name in names or list(CALLS):
        try:
            CALLS[name]()
        except SmokeCheckFailed as exc:  # 메시지는 크기뿐이다
            failed += 1
            print(f"[{name}] 실패: {exc}")
        except Exception as exc:  # noqa: BLE001 - 시험 결과를 보고한다
            failed += 1
            print(f"[{name}] 실패: {describe_error(exc)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
