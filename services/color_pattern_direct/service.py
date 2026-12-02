"""컬러 패턴 바로 생성 서비스 — 명세서 없이 사진에서 컬러 패턴 한 장을 만든다.

API 호출은 한 번이다. 입력 사진·라벨·순서는 color_pattern Step 2와 같은
photo_input 함수가 정하고, 명세서 파트만 없다. 공급자는 Google(Gemini 채팅
세션)과 OpenAI(images.edit) 둘이다.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from services import engine, openai_images
from services.color_pattern import photo_input
from services.color_pattern_direct.prompts import DIRECT_UNFOLD_PROMPT
from services.utils import images

MODEL = "gemini-nano-banana-2.1"
PROVIDERS = ("google", "openai")

SERVICE = "color_pattern_direct"

ORDINALS = ("첫", "두", "세", "네", "다섯", "여섯")


def openai_prompt(view_labels: list[str], prompt: str = DIRECT_UNFOLD_PROMPT) -> str:
    """OpenAI는 이미지 사이에 라벨을 끼울 수 없으므로 순서를 프롬프트 앞머리에 적는다."""
    order = [f"{ORDINALS[i]} 번째 이미지는 {label}" for i, label in enumerate(view_labels)]
    order.append(f"마지막 이미지는 {photo_input.GUIDE_LABEL}.")
    return ", ".join(order) + "\n" + prompt


def prompt_for(provider: str, photos, prompt: str = DIRECT_UNFOLD_PROMPT) -> str:
    """공급자에게 실제로 보내는 프롬프트. OpenAI는 이미지 순서 앞머리가 붙는다."""
    if provider == "openai":
        return openai_prompt([label for label, _ in photo_input.unfold_photos(photos)], prompt)
    return prompt


def generate(photos, guide_path: Path, provider: str = "google", archive=None,
             prompt: str = DIRECT_UNFOLD_PROMPT) -> engine.StepResponse:
    """한 번 호출해 응답을 그대로 돌려준다. 이미지가 없어도 예외를 내지 않는다.

    prompt는 실험용 변형을 보낼 때만 바꾼다. 서비스 실행(run)은 늘 기본 프롬프트다.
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


def run(shoe_dir: Path, guide_path: Path, out, provider: str = "google", archive=None) -> Path:
    """저장된 컬러 패턴 PNG 경로를 반환한다."""
    if provider not in PROVIDERS:
        raise ValueError(f"알 수 없는 공급자입니다: {provider} (가능: {', '.join(PROVIDERS)})")
    images.load(guide_path)
    photos = photo_input.resolve(shoe_dir)

    response = generate(photos, guide_path, provider, archive)
    out.save_step(
        service=SERVICE, step=1, name="direct_unfold",
        description=f"바로 생성 - 사진 → 컬러 패턴 ({provider})",
        prompt=prompt_for(provider, photos), response=response.text,
        generated_images=response.images,
    )

    # 앞선 실행이 남긴 PNG를 이번 결과로 돌려주지 않도록 이번 응답을 본다.
    image_path = out.service_dir(SERVICE) / "step_1_direct_unfold_generated_01.png"
    if not response.images or not image_path.exists():
        raise RuntimeError(
            f"{SERVICE}({provider})가 이미지를 만들지 못했습니다: {image_path}\n"
            f"안전 필터나 일시 오류로 이미지 없이 응답했을 수 있습니다."
        )
    return image_path
