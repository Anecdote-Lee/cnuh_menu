#!/bin/bash
# 프로젝트 루트에서 실행: ./run.sh
cd "$(dirname "$0")"
uvicorn app.main:app --host 0.0.0.0 --port 8000
