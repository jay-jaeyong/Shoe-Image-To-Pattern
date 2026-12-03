# Shoe-Image-To-Pattern

신발 실물 사진을 입력받아 Gemini로 재단 패턴(Pattern)을 생성합니다.
전체 파이프라인(`run.sh`, `scripts/run_all.py`)은 서비스 두 개를 순서대로 실행합니다:
`color_pattern_direct`(사진에서 바로 컬러 패턴, Gemini 한 번 호출 + 배경 정리)와
`sketch_pattern`(라인 아트 변환, 독립 세션). 부품 관찰 → 패턴 펼치기 두 단계로 만드는
`color_pattern`은 `scripts/run_service.py color_pattern`으로만 실행합니다.

```
inputs/photos/<신발>/            (lateral, medial, heel, top 네 장)
  → color_pattern_direct 서비스
      gemini-nano-banana-2.1 (바로 생성)     → 2D 컬러 패턴 이미지
      배경 정리 (코드)                        → 배경에 떨어진 틀 라벨·지시선을 주변 배경색으로
  → sketch_pattern 서비스
      gemini-nano-banana-2.1 (라인 아트 변환) → 라인 아트 패턴 이미지
  → outputs/<레이블>/
```

이미지 출력은 2K, 2:3(1696×2528)입니다.

서비스끼리는 세션을 공유하지 않습니다. `sketch_pattern`이 신발 사진과 부품 명세서를 보면
평면 패턴을 트레이싱하는 대신 3D 신발을 다시 그리기 때문에, 서비스 경계가 곧 세션 경계입니다.
서비스 사이의 핸드오프는 파일 하나(컬러 패턴 PNG)입니다.

---

## 빠른 시작

```bash
git clone git@github.com:jay-jaeyong/Shoe-Image-To-Pattern.git
cd Shoe-Image-To-Pattern

echo "your_api_key" > config/APIkey          # API 키
mkdir -p inputs/photos/나이키_탄준           # 사진 배치 (왼쪽 신발, 네 장)
cp ~/사진/바깥쪽.webp inputs/photos/나이키_탄준/lateral.webp
cp ~/사진/안쪽.webp   inputs/photos/나이키_탄준/medial.webp
cp ~/사진/뒤쪽.webp   inputs/photos/나이키_탄준/heel.webp
cp ~/사진/위쪽.webp   inputs/photos/나이키_탄준/top.webp

./run.sh --input inputs/photos/나이키_탄준
```

기본 가이드라인 `inputs/guides/guideline_v2_2x3.png`는 Git에 없습니다. 처음 한 번
[guides](#guides--2d-펼침-틀) 절을 보고 만들어 두세요.

`run.sh`가 uv로 `.venv`와 의존성을 구성한 뒤 `scripts/run_all.py`를 실행합니다.
uv가 없으면 설치 여부를 물어봅니다. API 키, `--input`, 기본 가이드라인 파일이
없으면 API를 호출하기 전에 알려줍니다.

---

## inputs — 입력 폴더

사람이 채우는 폴더입니다. 가이드라인, 사진, 컬러 패턴 모두 Git으로 추적하지 않습니다.

```
inputs/
├── guides/                                  # Git 제외
│   ├── guideline_v2.jpg                     # v2 원본 틀 (직접 넣음)
│   ├── guideline_v2_2x3.png                 # 기본 가이드라인 (스크립트로 생성)
│   ├── guideline.png                        # 두 단계 color_pattern용 예전 원본 틀 (1468×1550)
│   └── guideline_2x3.png                    # 두 단계 color_pattern·실험 1~3용 예전 틀
├── photos/                                  # Git 제외 — color_pattern(_direct) 입력
│   └── 나이키_탄준/
│       ├── lateral.webp
│       ├── medial.webp
│       ├── heel.webp
│       └── top.webp
└── color_patterns/                          # Git 제외 — sketch_pattern 단독 실행 입력
    ├── 나이키_탄준_color.png
    └── 뉴발란스_992_color.png
```

### photos — 파일명이 곧 뷰 라벨입니다

`inputs/photos/<신발>/` 안의 **파일명으로 각도를 판별합니다.** 정해진 이름이 아니면 무시됩니다.

| 파일명 | 프롬프트에 붙는 라벨 |
|--------|---------------------|
| `lateral.*` | 바깥쪽 측면(lateral) |
| `medial.*` | 안쪽 측면(medial) |
| `front.*` | 앞쪽에서 본 모습(front) |
| `heel.*` | 뒤쪽에서 본 모습(heel) |
| `top.*` | 위에서 본 모습(top) |
| `bottom.*` | 바닥(bottom) |

- 확장자는 `webp`, `jpg`, `jpeg`, `png` 중 하나입니다. 같은 뷰에 여러 확장자가 있으면 이 순서로 하나만 고릅니다.
- **파이프라인(`color_pattern_direct`)은 `lateral`, `medial`, `heel`, `top` 네 장이 모두 있어야 합니다.**
  하나라도 없으면 API를 부르기 전에 없는 뷰 이름을 알려주고 멈춥니다. 이 네 장을 이 순서로
  (각 사진 앞에 라벨을 붙여) 보내고 이어서 가이드라인을 보냅니다. `front`와 `bottom`은 있어도 보내지 않습니다.
- **사진은 왼쪽 신발이어야 합니다.** 틀이 왼쪽 신발 기준(오른쪽 반쪽 = 바깥쪽, 왼쪽 반쪽 = 안쪽)입니다.
  `heel`과 `top`은 한 짝만 남긴 사진이어야 합니다(두 짝이 함께 찍힌 사진은 쓰지 않습니다).
  코드로 검사하지 않으니 사진을 넣을 때 확인하세요.
- 두 단계 `color_pattern`은 하나라도 인식되면 실행됩니다. **Step 1(부품 관찰)은 찾은 사진을 전부** 위 표 순서대로 보내고, **Step 2(패턴 펼치기)는 `lateral`, `medial`, `heel`만** 직접 받습니다(heel은 자르지 않은 원본).
- 폴더 이름이 기본 출력 레이블이 됩니다.

### guides — 2D 펼침 틀

`--guide`를 주지 않으면 `inputs/guides/guideline_v2_2x3.png`(1468×2202, 2:3)를 씁니다.
가이드라인 이미지는 Git에 없습니다. 손대지 않은 원본 `guideline_v2.jpg`(또는 승인된 생성본
`guideline_v2_2x3.png`)는 둘 다 Git에서 제외되어 있으니 프로젝트 담당자에게 받으세요. 원본을
`inputs/guides/guideline_v2.jpg`에 두고 한 번 실행합니다.

```bash
uv run python scripts/make_guideline_v2.py
```

스크립트는 밝기 250 이상을 흰색으로 올려 잔흔을 지우고, 틀을 1468×2202 캔버스에 균등 축소해
가운데 놓습니다(배율 0.3746, 여백 좌우 215·위아래 281). 라벨은 왼쪽에 "안쪽 측면(medial)",
오른쪽에 "바깥쪽 측면(lateral)", 위쪽 변의 왼쪽·오른쪽 구간 가운데에 "절개면" 두 개를 지시선과
함께 적습니다. 기존 파일이 있으면 그 파일과 다른 픽셀 수를 출력합니다.

라벨 글꼴은 macOS의 AppleSDGothicNeo(`/System/Library/Fonts/AppleSDGothicNeo.ttc`)이고 스크립트는 이 글꼴만
씁니다. 글꼴을 열 수 없으면 다른 글꼴로 바꾸지 않고 파일을 저장하기 전에 멈춥니다. 실험에 쓴 틀과
픽셀이 같은 틀은 이 글꼴이 있는 macOS에서만 만들어집니다. 다른 시스템에서는 스크립트를 돌리지 말고
승인된 `guideline_v2_2x3.png`를 `inputs/guides/`에 복사해 두세요.

두 단계 `color_pattern`(`run_service.py color_pattern`)은 `--guide`가 없으면 예전 틀
`inputs/guides/guideline_2x3.png`를 씁니다. 그 프롬프트가 lateral을 왼쪽 반쪽에 두는 이 틀을 전제로 하기
때문입니다. 예전 2:3 틀은 원본 두 장에서 만듭니다.

```bash
# 필요한 원본: inputs/guides/guideline.png (1468×1550, 라벨 있는 틀)
#             guides/회전_5도_선수정_v3.png (1381×1538, 라벨 없는 틀)
uv run python scripts/mark_guideline_margin.py
```

스크립트는 원본 틀을 2:3 캔버스 세로 가운데에 놓고, "절개면" 지시선을 각 반쪽의
위쪽 긴 변으로 옮기고, 옅은 회색 잔상을 지웁니다. 전후 비교 이미지는
`outputs/experiments/2026-11-30_direct/guide_compare.png`에 씁니다. `guideline.png`는
덮어쓰지 않습니다. 다른 틀을 쓰려면 `--guide`로 경로를 직접 지정하세요.

두 단계 `color_pattern`에서 가이드라인은 Step 2에서만 쓰이지만 **서비스 시작 시점에 미리 열어 확인합니다.**
경로가 틀렸을 때 Step 1의 유료 호출을 태우고 나서야 실패하지 않게 하기 위해서입니다.

### color_patterns — 스케치만 다시 뽑을 때

이미 만들어둔 컬러 패턴에서 라인 아트만 다시 뽑고 싶을 때 여기에 넣고
`run_service.py sketch_pattern`으로 실행합니다. 파일 하나든 폴더 전체든 받습니다.

---

## outputs — 출력 폴더

전부 Git 제외입니다. 실행 한 번이 `outputs/<레이블>/` 하나를 만듭니다.

```
outputs/
├── 나이키_탄준/
│   ├── color_pattern_direct/
│   │   ├── step_1_direct_unfold.md                  # 보낸 프롬프트와 응답 텍스트
│   │   ├── step_1_direct_unfold_attempts.json       # 시도별 종료 사유·이미지 수·토큰·시간·응답 앞부분
│   │   ├── step_1_direct_unfold_raw_01.png          # 배경 정리 전 생성 원본
│   │   └── step_1_direct_unfold_generated_01.png    # ★ 컬러 패턴 (배경 정리 후, 스케치 입력)
│   ├── sketch_pattern/
│   │   ├── step_1_line_art.md
│   │   └── step_1_line_art_generated_01.png         # ★ 라인 아트 패턴
│   └── chat_history.json                            # 두 세션의 턴을 모두 담은 히스토리
└── _runlogs/                                        # run_parallel.sh 실행 로그
    └── 나이키_탄준.log
```

`.md` 파일에는 그 스텝에 보낸 프롬프트와 받은 텍스트 응답이 들어갑니다. 두 단계 `color_pattern`을
`run_service.py`로 돌리면 `color_pattern/` 폴더에 `step_1_part_survey.md`(부품 명세서)와
`step_2_pattern_unfold_generated_01.png`(컬러 패턴)가 생깁니다.

### 배경 정리 (`color_pattern_direct`)

모델이 틀의 라벨 글자("절개면", "바깥쪽 측면(lateral)" 등)나 회색 지시선을 결과 배경에 남기는 일이
있습니다. 생성 이미지에서 배경보다 어두운 연결 덩어리 가운데 **틀 밖에 있고, 캔버스 면적의 0.5% 미만이고,
패턴 본체와 떨어져 있고(본체 바깥 배경에 있고 본체에서 32픽셀 넘게 뻗어 나감), 무채색이고 어두운 것**만
지웁니다(`services/color_pattern_direct/background_cleanup.py`). 그다음 패턴 본체에 붙은 가는 지시선도
지웁니다. 틀 밖에서 길고 곧게 뻗은 무채색 가는 선(7x7 열기에서 사라지는 픽셀)만 대상이고, 두꺼운 원단은 건드리지 않습니다.
- **틀 밖:** 이번 생성에 보낸 틀의 외곽선 안쪽을 결과 크기로 늘려, 거기에 닿거나 그 둘레 3% 여백 안에만
  있는 덩어리는 지우지 않습니다. 흰 원단은 배경과 구별되지 않아 그 위의 로고·무늬가 떨어진 덩어리처럼
  보이기 때문입니다.
- **배경 밝기:** 캔버스 가장자리 8픽셀 띠의 중앙값으로 재고, 그보다 12 넘게 어두운 픽셀을 덩어리로 봅니다.
  투명도가 있으면 먼저 흰 바탕에 합칩니다.
- **무채색이고 어두움:** 채도는 픽셀마다 보고, 평균 밝기는 185 이하여야 합니다(틀의 라벨은 검은 글자와
  회색 지시선입니다).

지운 자리는 순백이 아니라
그 바로 바깥 배경의 색(채널별 중앙값)으로 채웁니다. 모델 결과의 배경이 옅은 회색일 때가 많아서입니다.
주변에 배경 픽셀이 없을 때만 흰색으로 채웁니다. 하나라도 맞지 않으면 그대로 둡니다.
패턴 본체 픽셀, 이미지 크기, 프레이밍은 바꾸지 않습니다. 그래서 패턴 외곽에 붙어 남은 틀 선이나
본체에 닿은 지시선은 지워지지 않습니다. 잔류를 검사해 실패시키거나 다시 생성하지는 않습니다.
정리 전 원본(`..._raw_01.png`)과 정리 후 결과(`..._generated_01.png`)를 둘 다 저장하고, 정리 후 결과를
스케치 단계로 넘깁니다.

### 레이블 정하는 규칙

| 상황 | 레이블 |
|------|--------|
| `--label`을 주면 | 그 값 |
| 입력이 폴더면 | 폴더 이름 (`나이키_탄준`) |
| 입력이 파일이면 | 확장자 뗀 파일명 (`나이키_탄준_color`) |
| 그것도 없으면 | 실행 시각 (`20260831_142530`) |

`--repeat N`을 주면 `<레이블>-1`, `<레이블>-2`처럼 번호가 붙습니다. `--repeat 1`(기본값)이면
접미사가 붙지 않습니다. **같은 레이블로 다시 실행하면 이전 결과를 덮어씁니다.**

---

## 스크립트 사용법

`scripts/` 아래 세 개가 전부입니다. 모두 저장소 루트에서 실행합니다.

### run_all.py — 전체 파이프라인

```bash
./run.sh --input inputs/photos/나이키_탄준
uv run python scripts/run_all.py --input inputs/photos/나이키_탄준
```

`color_pattern_direct` → `sketch_pattern` 순서로 실행합니다. `color_pattern_direct`가 배경 정리까지
마친 컬러 패턴 파일을 그대로 `sketch_pattern`에 넘깁니다.
`run.sh`는 여기에 환경 구성과 사전 확인을 얹은 래퍼이고 인자를 그대로 전달합니다.

| 인자 | 기본값 | 설명 |
|------|--------|------|
| `--input` | (필수) | `inputs/photos/<신발>/` 폴더 |
| `--out` | `outputs` | 출력 루트 |
| `--label` | 입력에서 유도 | 출력 폴더 이름 |
| `--repeat` | `1` | 같은 입력을 N번 실행 |
| `--guide` | `inputs/guides/guideline_v2_2x3.png` | 2D 펼침 틀 |
| `--verbose`, `-v` | 꺼짐 | SDK 디버그 로그까지 출력 |

### run_service.py — 서비스 하나만

```bash
# 컬러 패턴만 (파이프라인과 같은 바로 생성)
uv run python scripts/run_service.py color_pattern_direct --input inputs/photos/나이키_탄준

# 두 단계 color_pattern (부품 관찰 → 패턴 펼치기). 기본 틀은 예전 guideline_2x3.png
uv run python scripts/run_service.py color_pattern --input inputs/photos/나이키_탄준

# 이미 있는 컬러 패턴에서 라인 아트만
uv run python scripts/run_service.py sketch_pattern --input inputs/color_patterns/나이키_탄준_color.png

# 폴더를 주면 안의 이미지마다 한 번씩
uv run python scripts/run_service.py sketch_pattern --input inputs/color_patterns --label batch
```

인자는 `run_all.py`와 같고 서비스 이름을 첫 인자로 받습니다
(`color_pattern`, `color_pattern_direct`, `sketch_pattern`). `--guide`는 `color_pattern`과
`color_pattern_direct`에서만 쓰입니다. 주지 않으면 `color_pattern_direct`는 `inputs/guides/guideline_v2_2x3.png`,
`color_pattern`은 `inputs/guides/guideline_2x3.png`를 씁니다. 필요한 사진이 없을 때는 없는 뷰 이름을
그대로 보여 주고, API 오류는 예외 종류·HTTP 상태·요청 ID만 보여 줍니다(`run_all.py`도 같습니다).

`color_pattern_direct`는 Gemini(`gemini-nano-banana-2.1`)만 씁니다. 설정은 2K, 2:3, thinking high,
temperature 0, 출력 토큰 한도 16384이고, 이미지 없는 응답은 새 세션으로 최대 2회 다시 요청합니다.
일부 신발은 생각이 끝없이 이어져 한도를 모두 쓰고 이미지 없이 끝납니다(temperature 0이라 매번 같습니다).
한도를 모델 최대값 32768로 올려도 생각이 그만큼 더 길어질 뿐이라 16384로 둡니다. 이런 신발은 대체 경로
없이 실패하고, 오류 메시지와 `step_1_direct_unfold_attempts.json`에 종료 사유(`MAX_TOKENS`)가 남습니다.
OpenAI(`gpt-image-2.6-sunburst`)는 운영 실행에서 빠졌고, 실험 재현용 코드(`services/openai_images.py`,
`color_pattern_direct.service.generate(provider="openai")`)로만 남아 있습니다.

`sketch_pattern`에 폴더를 주면 안의 이미지마다 `<레이블>_<파일명>` 레이블로 따로 실행합니다.
확장자만 다른 동명 파일이 섞여 있어도 서로 덮어쓰지 않게 이름을 구분합니다.

### run_parallel.sh — 여러 신발을 동시에

```bash
uv sync                                        # .venv가 먼저 있어야 합니다

scripts/run_parallel.sh                        # 모든 신발, 전체 파이프라인 (run_all.py)
scripts/run_parallel.sh color_pattern          # 모든 신발, color_pattern만
scripts/run_parallel.sh --jobs 2 --repeat 3
JOBS=6 REPEAT=3 scripts/run_parallel.sh        # 환경변수로도 됩니다
```

`inputs/photos/*/`를 훑어 신발 폴더마다 하나씩 돌립니다. 동시 실행은 기본 4개이고
`--jobs`로 조절합니다. 진행 상황은 `OK`/`FAIL` 한 줄로 나오고, 자세한 출력은
`outputs/_runlogs/<신발>.log`에 쌓입니다.

`run.sh` 대신 `.venv/bin/python`을 직접 부릅니다. `run.sh`는 매번 `uv sync`를 하는데
여러 개가 동시에 돌면 venv 락을 두고 경쟁하기 때문입니다.

**`sketch_pattern`은 이 스크립트로 실행할 수 없습니다.** 이 스크립트가 훑는 건 신발 사진
폴더인데 `sketch_pattern`의 입력은 컬러 패턴 파일이라서, 지정하면 실행 전에 거부합니다.
컬러 패턴 여러 장은 위의 `run_service.py sketch_pattern --input <폴더>`를 쓰세요.

---

## 폴더 구조

```
Shoe-Image-To-Pattern/
├── run.sh                        # ★ 환경 구성 + 전체 실행
├── pyproject.toml / uv.lock      # 의존성 (requirements.txt도 같은 내용)
│
├── config/                       # AI API 연결 설정
│   ├── api_config.py             # API 키 로드
│   └── gemini.py                 # 연결·생성 파라미터, 재시도 (모델명은 여기 없음)
│
├── services/
│   ├── engine.py                 # 세션 생성, 재시도 전송, 결과 저장, 히스토리 아카이브
│   ├── openai_images.py          # OpenAI images.edit 한 번 호출
│   ├── utils/images.py           # 이미지 로드·라벨 유틸
│   ├── color_pattern/
│   │   ├── service.py            # SURVEY_MODEL·UNFOLD_MODEL 선언, 스텝마다 세션 하나
│   │   ├── photo_input.py        # 신발 폴더 해석, 뷰 라벨, parts 조립
│   │   ├── prompts.py            # Step 1·2 프롬프트
│   │   ├── schema.py             # Survey / Part / Marking / Symmetry
│   │   ├── step_1_part_survey.py
│   │   └── step_2_pattern_unfold.py
│   ├── color_pattern_direct/
│   │   ├── service.py            # 파이프라인의 컬러 패턴: Gemini 한 번 호출 + 배경 정리
│   │   ├── background_cleanup.py # 배경에 떨어진 틀 라벨·지시선 지우기
│   │   └── prompts.py            # DIRECT_UNFOLD_PROMPT (v2 틀용)
│   └── sketch_pattern/
│       ├── service.py            # MODEL 선언, 자기 세션으로 한 스텝 실행
│       ├── prompts.py            # LINE_ART_PROMPT
│       └── step_1_line_art.py
│
├── scripts/
│   ├── run_all.py                # 파이프라인: color_pattern_direct → sketch_pattern
│   ├── run_service.py            # 서비스 하나 실행
│   ├── run_parallel.sh           # 신발 폴더 병렬 실행
│   ├── make_guideline_v2.py      # 기본 가이드라인(v2 틀) 생성
│   ├── mark_guideline_margin.py  # 예전 2:3 가이드라인 생성
│   ├── experiments/              # 실험 스크립트 (아래 참조)
│   └── _common.py                # 기본 가이드 경로, 레이블·로깅 공용 헬퍼
│
├── utils/logging_utils.py        # Step 컨텍스트 로그 필터
├── tests/                        # unittest (API 호출 없음)
├── docs/                         # 설계 문서
├── inputs/                       # 입력 (위 참조)
└── outputs/                      # 출력 (위 참조)
```

모델명은 전역 설정이 아니라 각 `service.py`의 모델 상수입니다.
`chats.create(model=...)`가 세션 생성 시점에 모델을 고정하기 때문에, 모델은
세션 단위 = 서비스 단위 값입니다.

---

## 데이터 흐름

### color_pattern_direct — 바로 생성 (파이프라인)

| 항목 | 내용 |
|------|------|
| **입력** | `lateral` + `medial` + `heel` + `top` (각각 라벨과 함께) + 가이드라인 라벨·이미지 + 프롬프트 |
| **프롬프트** | `DIRECT_UNFOLD_PROMPT`: 실물 우선 규칙으로 v2 틀에 펼침. 틀의 라벨·지시선·외곽선을 결과에 남기지 말 것 |
| **모델** | `gemini-nano-banana-2.1`, 2K, 2:3, thinking high, temperature 0, 출력 토큰 16384 |
| **후처리** | 배경 정리 (위 [배경 정리](#배경-정리-color_pattern_direct) 절) |
| **출력** | 2D 컬러 패턴 이미지 (정리 전 원본도 저장) |

### color_pattern — Step 1: 부품 관찰

| 항목 | 내용 |
|------|------|
| **입력** | 신발 폴더에서 인식된 사진 전부 (뷰 선언 순서) |
| **라벨** | 각 사진 앞에 `[바깥쪽 측면(lateral)]` 형태 텍스트를 붙여 전달 |
| **프롬프트** | Upper를 재단 부품 단위로 읽어 명세서 작성. 확인 못 한 부위는 '미확인'으로 명시 |
| **모델** | `gemini-4-hydrogen`, thinking high, temperature 0 |
| **응답 모달리티** | 이 스텝만 `["TEXT"]` + `response_schema=Survey`로 JSON 강제 |
| **출력** | 부품 명세서 텍스트 |

### color_pattern — Step 2: 패턴 펼치기

| 항목 | 내용 |
|------|------|
| **모델·세션** | `gemini-nano-banana-2.1`, Step 1과 다른 새 세션 (Step 1 대화 기록 없음) |
| **입력** | `lateral` + `medial` + `heel` (각각 라벨과 함께) + 가이드라인 라벨·이미지 + Step 1 명세서 원문 + 프롬프트 |
| **프롬프트** | 실물 우선 규칙에 따라 Upper를 3D → 2D로 전개 |
| **출력** | 2D 컬러 패턴 이미지 |

### sketch_pattern — 라인 아트 변환

| 항목 | 내용 |
|------|------|
| **입력** | 컬러 패턴 이미지 한 장 (독립 세션 — 신발 사진도 명세서도 보지 않음) |
| **프롬프트** | 컬러 패턴을 정밀 복제해 라인 아트로 변환 |
| **출력** | 라인 아트 패턴 이미지 |

---

## API 키 설정

### Gemini

아래 중 하나를 고릅니다. 위에서부터 먼저 찾은 것을 씁니다.

```bash
echo "your_api_key" > config/APIkey             # A. 파일 (권장, gitignore 대상)
export GEMINI_API_KEY_FILE=~/Documents/키.txt   # B. 레포 밖 키 파일 경로
export GEMINI_API_KEY=your_api_key              # C. 환경변수
echo "GEMINI_API_KEY=your_api_key" > .env       # D. .env 파일
```

아무것도 없으면 `config/api_config.py`의 `EXTERNAL_KEY_FILES` 기본 경로
(`~/Documents/geminiapi.txt`)를 읽습니다. 키 값은 로그에 남지 않고 어느 경로에서
읽었는지만 출력됩니다.

### OpenAI (실험 재현용에서만)

```bash
echo "your_openai_key" > config/OpenAIkey       # A. 파일 (gitignore 대상)
export OPENAI_API_KEY=your_openai_key           # B. 환경변수 (.env도 읽음)
```

`config/OpenAIkey`를 먼저 읽고, 없으면 `OPENAI_API_KEY`를 읽습니다. 공백·줄바꿈이나
보이지 않는 문자가 든 키는 출처만 알리고 거부합니다.

---

## 수정할 곳

| 바꾸고 싶은 것 | 파일 |
|---------------|------|
| 프롬프트 | `services/color_pattern_direct/prompts.py`, `services/color_pattern/prompts.py`, `services/sketch_pattern/prompts.py` |
| 배경 정리 기준값 | `services/color_pattern_direct/background_cleanup.py`의 모듈 상수 |
| 모델 | 각 서비스 `service.py`의 모델 상수, OpenAI는 `services/openai_images.py` |
| 생성 파라미터·재시도 | `config/gemini.py` |
| 뷰 파일명·전송 순서 | `services/color_pattern/photo_input.py` |

---

## 실험: 명세서 없는 바로 생성 (2026-11-30)

`scripts/experiments/direct_color_pattern/`에 업그레이드된 `color_pattern`, Gemini 바로 생성,
OpenAI 바로 생성을 같은 조건으로 비교한 스크립트가 있습니다. 결과와 결론은
[docs/experiments/2026-11-30-direct-color-pattern.md](docs/experiments/2026-11-30-direct-color-pattern.md)에 있습니다.

| 스크립트 | 하는 일 |
|---|---|
| `smoke_calls.py` | 새 모델 시험 호출 (유료) |
| `run_experiment.py` | 조건 3 × 신발 5 × 4회 생성, `runs.jsonl` 기록. 멈춰도 이어서 돌림 (유료) |
| `make_judging.py` | 조건을 가린 신발별 판정 HTML 생성 (`features.json`의 특징 목록 사용) |
| `aggregate.py` | 판정 JSON을 조건별·신발별 표와 평가 이유 문서로 집계 |
| `validate_cleanup.py` | 실험 4·5 출력 62장에 배경 정리를 적용해 장별 결과표와 정리 전후 비교 이미지(`outputs/experiments/cleanup_validation/`)를 만듦 (API 호출 없음) |

실험 프롬프트는 운영 프롬프트와 따로 `prompt_variants.py`에 있습니다. `BASE_DIRECT_PROMPT`는
운영 프롬프트를 v2로 바꾸기 전의 것을 바이트 그대로 둔 것이고, 모든 실험 변형은 여기서 만듭니다.
실험 1~3의 기본 틀은 예전 `inputs/guides/guideline_2x3.png` 그대로입니다.

---

## 테스트

```bash
uv run python -m unittest discover -s tests -q
```

실제 API를 호출하지 않습니다. API 키가 없어도 전부 통과해야 합니다.
`tests/golden/`은 Gemini에 실제로 보내는 요청 구조를 고정한 기록입니다.
테스트를 통과시키려고 이 파일들을 고치면 안 됩니다.

---

## 요구사항

- Python 3.11+
- `google-genai >= 1.0.0`, `openai >= 3.60.0`, `Pillow >= 10.0.0`, `python-dotenv >= 1.0.0`
- [uv](https://docs.astral.sh/uv/) (`run.sh`가 없으면 설치를 제안합니다)
