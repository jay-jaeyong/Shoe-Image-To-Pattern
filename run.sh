#!/usr/bin/env bash
#
# Lateral-To-Pattern 실행 스크립트
# ---------------------------------
# 처음 받은 사람도 `./run.sh` 한 번이면 환경 구성부터 실행까지 끝납니다.
# uv가 가상환경(.venv)과 의존성 설치를 알아서 처리합니다.
#
# 사용법:
#   ./run.sh --input inputs/photos/나이키_탄준
#   ./run.sh --input inputs/photos/나이키_탄준 --verbose
#   scripts/run_all.py 인자는 그대로 전달됩니다 (--out, --label, --repeat, --guide 등)
#
set -euo pipefail

cd "$(dirname "$0")"

# ── 1. uv 준비 ────────────────────────────────────────────────────────────────
if ! command -v uv >/dev/null 2>&1; then
    # Homebrew 등으로 설치했지만 PATH에 없는 경우를 먼저 확인
    for candidate in "$HOME/.local/bin/uv" "/opt/homebrew/bin/uv" "/usr/local/bin/uv"; do
        if [ -x "$candidate" ]; then
            export PATH="$(dirname "$candidate"):$PATH"
            break
        fi
    done
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "[run.sh] 이 프로젝트는 uv가 필요합니다. (https://docs.astral.sh/uv/)"
    if [ -t 0 ]; then
        printf "[run.sh] 지금 설치할까요? (astral.sh 공식 스크립트 실행) [Y/n] "
        read -r answer
        case "${answer:-y}" in
            [Nn]*)
                echo "[run.sh] 설치를 건너뜁니다. 직접 설치 후 다시 실행하세요:"
                echo "         curl -LsSf https://astral.sh/uv/install.sh | sh"
                echo "         (macOS Homebrew: brew install uv)"
                exit 1
                ;;
        esac
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$PATH"
    else
        echo "[run.sh] 아래 명령으로 설치한 뒤 다시 실행하세요:"
        echo "         curl -LsSf https://astral.sh/uv/install.sh | sh"
        echo "         (macOS Homebrew: brew install uv)"
        exit 1
    fi
fi

# ── 2. API 키 확인 (없으면 미리 안내) ─────────────────────────────────────────
if [ ! -s "config/APIkey" ] \
   && [ -z "${GEMINI_API_KEY:-}" ] \
   && [ -z "${GEMINI_API_KEY_FILE:-}" ] \
   && [ ! -s ".env" ] \
   && [ ! -s "$HOME/Documents/geminiapi.txt" ]; then
    echo "[run.sh] Gemini API 키를 찾을 수 없습니다. 아래 중 하나를 설정하세요:"
    echo "         1) echo \"your_api_key\" > config/APIkey"
    echo "         2) export GEMINI_API_KEY_FILE=/path/to/keyfile"
    echo "         3) export GEMINI_API_KEY=your_api_key"
    exit 1
fi

# ── 3. 입력 확인 ─────────────────────────────────────────────────────────────
# --input은 scripts/run_all.py의 필수 인자입니다. 여기서 먼저 안내합니다.
has_input=0
has_guide=0
for arg in "$@"; do
    case "$arg" in
        --input|--input=*)
            has_input=1
            ;;
        --guide|--guide=*)
            has_guide=1
            ;;
    esac
done

if [ "$has_input" -eq 0 ]; then
    echo "[run.sh] --input이 필요합니다. 신발 사진 폴더를 지정하세요:"
    echo "         ./run.sh --input inputs/photos/나이키_탄준"
    exit 1
fi

# --guide를 주지 않았을 때만 기본 틀이 있어야 합니다.
if [ "$has_guide" -eq 0 ] && [ ! -f "inputs/guides/guideline_v2_2x3.png" ]; then
    echo "[run.sh] 기본 가이드라인 inputs/guides/guideline_v2_2x3.png를 찾지 못했습니다."
    echo "         inputs/guides/guideline_v2.jpg를 두고 아래 명령으로 만들거나, --guide로 다른 경로를 지정하세요."
    echo "         uv run python scripts/make_guideline_v2.py"
    echo "         같은 픽셀의 틀은 macOS의 AppleSDGothicNeo 글꼴로만 만들어집니다. 다른 시스템에서는"
    echo "         macOS에서 만든 PNG를 inputs/guides/에 복사해 두세요."
    exit 1
fi

# ── 4. 의존성 동기화 후 실행 ──────────────────────────────────────────────────
# uv run 이 .venv 생성과 의존성 설치를 자동으로 처리합니다.
echo "[run.sh] 환경 준비 중..."
uv sync --quiet

echo "[run.sh] 파이프라인 실행 (color_pattern_direct → sketch_pattern)"
exec uv run python scripts/run_all.py "$@"
