#!/bin/bash
# PostgreSQL 설치 후, cnuhmenu 사용자와 DB 생성 (Ubuntu/Lightsail)
# 사용법: sudo ./scripts/setup_postgres.sh
# 비밀번호 변경: sudo CNUHMENU_DB_PASSWORD=원하는비밀번호 ./scripts/setup_postgres.sh

set -e
DB_USER="postgres"
DB_PASS="${CNUHMENU_DB_PASSWORD:-postgres}"
DB_NAME="cnuhmenu"

echo "== PostgreSQL 설치 확인 =="
if ! command -v psql &>/dev/null; then
  apt-get update && apt-get install -y postgresql postgresql-contrib
  systemctl start postgresql || true
  systemctl enable postgresql 2>/dev/null || true
fi

echo "== 사용자 및 DB 생성 =="
# 사용자 생성 (이미 있으면 비밀번호만 변경)
sudo -u postgres psql -v ON_ERROR_STOP=0 -c "CREATE USER ${DB_USER} WITH PASSWORD '${DB_PASS}';" 2>/dev/null || true
sudo -u postgres psql -v ON_ERROR_STOP=0 -c "ALTER USER ${DB_USER} WITH PASSWORD '${DB_PASS}';" 2>/dev/null || true
# DB 생성 (이미 있으면 무시)
sudo -u postgres psql -v ON_ERROR_STOP=0 -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER};" 2>/dev/null || true
sudo -u postgres psql -d "${DB_NAME}" -c "GRANT ALL ON SCHEMA public TO ${DB_USER};" 2>/dev/null || true

echo ""
echo "완료. 프로젝트 루트의 .env 에 다음을 넣으세요:"
echo "DATABASE_URL=postgresql+asyncpg://${DB_USER}:${DB_PASS}@localhost:5432/${DB_NAME}"
echo ""
echo "이후: python3 init_db.py  로 테이블 생성 및 샘플 데이터 삽입"
