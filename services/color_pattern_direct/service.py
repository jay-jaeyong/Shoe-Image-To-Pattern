"""컬러 패턴 바로 생성 서비스 — 명세서 없이 사진에서 컬러 패턴 한 장을 만든다.

운영 실행(run)은 Gemini만 쓴다. lateral, medial, heel, top 네 장과 가이드라인, 프롬프트를
한 번에 보내고(photo_input.build_four_view_parts), 이 서비스 전용 설정(RUN_CONFIG)으로 부른다.
이미지 없는 응답은 새 세션으로 최대 EMPTY_RETRIES회 다시 요청한다. 생성 이미지는 배경 정리
(background_cleanup.clean_background)를 거쳐 돌려준다. 정리 전 원본은 step_1_direct_unfold_raw_01.png,
정리 후 결과는 step_1_direct_unfold_generated_01.png로 저장하고 정리 후 결과를 다음 단계로 넘긴다.
잔류를 검사해 실패시키거나 다시 생성하지는 않는다.

generate()는 실험 재현용이다(scripts/experiments/direct_color_pattern). lateral, medial, heel
세 장을 color_pattern Step 2와 같은 순서로 보내고, 세션 기본 설정을 쓴다. 공급자는
Google(Gemini 채팅 세션)과 OpenAI(images.edit) 둘이다.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from PIL import Image

from config.gemini import CHAT_CONFIG
from services import engine, openai_images
from services.color_pattern import photo_input
from services.color_pattern_direct.background_cleanup import clean_background, template_silhouette
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT

logger = logging.getLogger(__name__)

MODEL = "gemini-nano-banana-2.1"
PROVIDERS = ("google", "openai")

SERVICE = "color_pattern_direct"

# 운영 실행 전용 호출 설정. 세션 기본값(2K, 2:3, thinking high, temperature 0)에 출력 토큰
# 한도만 더한다. config/gemini.py의 세션 기본값과 다른 서비스 설정은 그대로다.
# 일부 신발은 생각이 끝없이 이어져 한도를 얼마로 두든 채운다(temperature 0이라 매번 같다). 모델 최대값
# 32768로 올려 봤지만 nike_air_max_95_big_bubble은 16384에서 15,726, 32768에서 31,453 토큰을 생각에 쓰고
# MAX_TOKENS로 끝났다. 그래서 16384로 둔다. 대체 경로(생각 수준·temperature 변경)는 두지 않고, 그런 신발은
# 이미지 없이 NoImageError로 실패한다. 실험 5를 재현하는 run_experiment.TOE_LABEL_CONFIG와는 따로 둔 상수다.
MAX_OUTPUT_TOKENS = 16384
RUN_CONFIG = CHAT_CONFIG.model_copy(update={"max_output_tokens": MAX_OUTPUT_TOKENS})
EMPTY_RETRIES = 2   # 이미지 없는 응답을 새 세션으로 다시 요청하는 최대 횟수

class NoImageError(RuntimeError):
    """모든 요청이 이미지 없이 끝났다. 정해진 안내 문장과 종료 사유(API가 정한 짧은 값)만 담으므로
    CLI가 그대로 보여 줘도 된다."""

    MESSAGE = (f"{SERVICE}가 {1 + EMPTY_RETRIES}번 요청해도 이미지를 받지 못했습니다. "
               "안전 필터나 일시 오류일 수 있으니 다시 실행하세요.")

    def __init__(self, finish_reasons: list[str | None] = ()) -> None:
        reasons = ", ".join(str(reason) for reason in finish_reasons)
        super().__init__(self.MESSAGE + (f" (종료 사유: {reasons})" if reasons else ""))


ORDINALS = ("첫", "두", "세", "네", "다섯", "여섯")


def openai_prompt(view_labels: list[str], prompt: str) -> str:
    """OpenAI는 이미지 사이에 라벨을 끼울 수 없으므로 순서를 프롬프트 앞머리에 적는다."""
    order = [f"{ORDINALS[i]} 번째 이미지는 {label}" for i, label in enumerate(view_labels)]
    order.append(f"마지막 이미지는 {photo_input.GUIDE_LABEL}.")
    return ", ".join(order) + "\n" + prompt


def prompt_for(provider: str, photos, prompt: str) -> str:
    """공급자에게 실제로 보내는 프롬프트. OpenAI는 이미지 순서 앞머리가 붙는다."""
    if provider == "openai":
        return openai_prompt([label for label, _ in photo_input.unfold_photos(photos)], prompt)
    return prompt


def generate(photos, guide_path: Path, provider: str = "google", archive=None, *,
             prompt: str) -> engine.StepResponse:
    """실험 재현용. 한 번 호출해 응답을 그대로 돌려준다. 이미지가 없어도 예외를 내지 않는다.

    프롬프트는 실험이 정한 것을 늘 직접 넘긴다. 운영 프롬프트는 v2 틀과 네 장 입력을 전제로
    하므로 이 세 장 경로의 기본값으로 쓰지 않는다.
    """
    if provider not in PROVIDERS:
        raise ValueError(f"알 수 없는 공급자입니다: {provider} (가능: {', '.join(PROVIDERS)})")
    if not photo_input.unfold_photos(photos):
        raise FileNotFoundError(
            f"바로 생성에 쓸 사진(lateral, medial, heel)이 하나도 없습니다: "
            f"{', '.join(str(path) for _, path in photos)}"
        )
    sent = prompt_for(provider, photos, prompt)
    parts = photo_input.build_direct_parts(photos, guide_path, prompt)
    if provider == "google":
        session = engine.new_session(MODEL)
        response = session.send(parts)
        if archive is not None:
            archive.extend(session.history)
        return response
    pictures = [p for p in parts if isinstance(p, Image.Image)]
    return openai_images.edit(pictures, sent)


TEXT_PREFIX = 200   # 시도 기록·경고에 남기는 응답 텍스트 앞부분 길이


def attempt_record(number: int, response: engine.StepResponse, seconds: float) -> dict:
    """시도 하나의 진단 기록. 응답 텍스트는 앞 TEXT_PREFIX자만 남기고, 예외 메시지는 담지 않는다."""
    usage = response.usage or {}
    return {"attempt": number, "finish_reason": response.finish_reason, "images": len(response.images),
            "output_tokens": usage.get("output_tokens"), "thoughts_tokens": usage.get("thoughts_tokens"),
            "seconds": seconds, "text": (response.text or "")[:TEXT_PREFIX]}


def request_image(parts: list, archive=None) -> list[tuple[engine.StepResponse, float]]:
    """운영 설정(RUN_CONFIG)으로 새 세션에 보낸다. 이미지 없는 응답이면 새 세션으로 최대 EMPTY_RETRIES회
    다시 보낸다. 시도마다 (응답, 걸린 초)를 돌려준다. 마지막 시도의 응답이 결과다.

    이미지 없는 시도는 왜 그랬는지 진단할 수 있게 WARNING으로 남긴다.
    """
    attempts = []
    total = 1 + EMPTY_RETRIES
    for number in range(1, total + 1):
        start = time.monotonic()
        session = engine.new_session(MODEL)
        response = session.send(parts, config=RUN_CONFIG)
        seconds = round(time.monotonic() - start, 2)
        attempts.append((response, seconds))
        if archive is not None:
            archive.extend(session.history)
        if response.images:
            break
        record = attempt_record(number, response, seconds)
        logger.warning("이미지 없는 응답 (시도 %d/%d): 종료 사유 %s, 이미지 %d장, 출력 %s·생각 %s 토큰, "
                       "%.2f초, 응답 텍스트 %r", number, total, record["finish_reason"], record["images"],
                       record["output_tokens"], record["thoughts_tokens"], seconds, record["text"])
    return attempts


def run(shoe_dir: Path, guide_path: Path, out, archive=None) -> Path:
    """저장된 컬러 패턴 PNG 경로를 반환한다."""
    # 빈 폴더여도 네 뷰가 모두 없다는 MissingViewsError로 알린다 (API 호출 전).
    parts = photo_input.build_four_view_parts(photo_input.find_views(shoe_dir), guide_path, DIRECT_UNFOLD_PROMPT)
    with Image.open(guide_path) as guide:   # 틀에 외곽선이 없으면 배경 정리를 못 하니 API 호출 전에 멈춘다
        template_silhouette(guide, guide.size)

    folder = out.service_dir(SERVICE)
    raw_path = folder / "step_1_direct_unfold_raw_01.png"
    image_path = folder / "step_1_direct_unfold_generated_01.png"
    for stale in (raw_path, image_path):   # 앞선 실행이 남긴 PNG를 이번 결과로 착각하지 않게 지운다
        stale.unlink(missing_ok=True)

    attempts = request_image(parts, archive)
    response = attempts[-1][0]
    # 시도별 진단 기록을 스텝 기록 옆에 남긴다 (이미지가 끝내 없어도 남는다).
    (folder / "step_1_direct_unfold_attempts.json").write_text(
        json.dumps([attempt_record(n, r, sec) for n, (r, sec) in enumerate(attempts, start=1)],
                   ensure_ascii=False, indent=2), encoding="utf-8")

    generated = []
    if response.images:
        # 세션은 google.genai types.Image(Pillow 이미지가 아님)를 돌려준다. 첫 이미지 원본을 그대로
        # 저장하고, 저장한 파일을 Pillow로 다시 열어 정리한다. 정리한 이미지 한 장만 결과로 저장한다.
        response.images[0].save(raw_path)
        with Image.open(raw_path) as raw, Image.open(guide_path) as guide:
            cleanup = clean_background(raw, guide)
        generated = [cleanup.cleaned]
        thin = sum(1 for blob in cleanup.removed if blob["kind"] == "thin_line")
        logger.info("배경 정리: 떨어진 무채색 덩어리 %d개, 본체에 붙은 가는 선 %d개를 주변 배경색으로 채웠습니다.",
                    len(cleanup.removed) - thin, thin)
    out.save_step(
        service=SERVICE, step=1, name="direct_unfold",
        description="바로 생성 - 사진 → 컬러 패턴 (배경 정리 후)",
        prompt=DIRECT_UNFOLD_PROMPT, response=response.text,
        generated_images=generated,
    )

    if not response.images:
        raise NoImageError([r.finish_reason for r, _ in attempts])
    if not image_path.is_file():
        raise RuntimeError(f"{SERVICE}가 정리한 컬러 패턴을 저장하지 못했습니다: {image_path}")
    return image_path
