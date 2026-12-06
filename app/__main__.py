"""python -m app : PORT(기본 8000) 환경변수로 웹 데모를 띄운다. 허깅페이스 Space 는 PORT=7860.

    PLANNER_PUBLIC=1 PORT=7860 python -m app     # Space 와 같은 공개 모드로 로컬 실행
"""
import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=os.environ.get("HOST", "0.0.0.0" if os.environ.get("PLANNER_PUBLIC") == "1" else "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")), access_log=False)
