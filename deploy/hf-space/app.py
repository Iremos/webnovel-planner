"""허깅페이스 Space (Gradio SDK · ZeroGPU 하드웨어) 진입점: Space 루트의 app.py.

scripts/make_space.py 가 저장소의 웹 앱 패키지 app/ 를 Space 에 webapp/ 로 복사한다
(루트 app.py 와 패키지 이름 app 이 겹치지 않게). 이 파일은 그 FastAPI 앱을 gr.mount_gradio_app 으로 감싸 7860 포트로 띄운다.

- 기존 웹 화면과 API 는 / 그대로, Gradio 화면은 /gradio 에 간단한 안내만 둔다.
- 공개 모드(PLANNER_PUBLIC=1): 운영자 키 사용 금지, 세션(X-Session)별 작품 분리, /tmp DB, 오래된 세션 정리.
- 이 앱은 GPU 를 쓰지 않는다(모델 호출은 방문자 키로 Gemini / Claude API). ZeroGPU 가 시작할 때
  @spaces.GPU 함수를 찾으므로 빈 함수를 하나 두지만, 부르지 않아 GPU 할당량을 쓰지 않는다.

    python app.py        # 로컬: http://localhost:7860
"""
import os

os.environ.setdefault("PLANNER_PUBLIC", "1")
os.environ.setdefault("PLANNER_PROVIDER", "gemini")
os.environ.setdefault("PLANNER_DB", "/tmp/webnovel-planner/planner.db")
# Space 는 GRADIO_SSR_MODE=True 를 주는데, 그러면 Gradio 가 Node SSR 서버를 7860 에 먼저 띄워 아래 uvicorn 과 포트가 겹친다.
os.environ["GRADIO_SSR_MODE"] = "False"

import gradio as gr  # noqa: E402
import spaces  # noqa: E402  (ZeroGPU 밖에서는 아무 일도 하지 않는다)

from webapp.main import app as api  # noqa: E402


@spaces.GPU(duration=5)
def gpu_placeholder() -> None:
    """ZeroGPU 용 빈 함수. 호출하지 않는다."""


GITHUB = "https://github.com/Iremos/webnovel-planner"

with gr.Blocks(title="웹소설 기획 초안 에이전트") as info:
    gr.Markdown(
        "# 웹소설 기획 초안 에이전트\n"
        "본문은 쓰지 않고, 셀링포인트부터 초반 6화 장면 구성까지 기획안을 선택지와 근거로 제안합니다.\n\n"
        "**[화면 열기 →](/)** · 키 없이 예시 대화·예시 작품을 볼 수 있고, '키 설정'에 Gemini / Claude 키를 넣으면 직접 기획할 수 있습니다.\n\n"
        f"코드·평가: [{GITHUB}]({GITHUB})"
    )

app = gr.mount_gradio_app(api, info, path="/gradio", ssr_mode=False)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "7860")), access_log=False)
