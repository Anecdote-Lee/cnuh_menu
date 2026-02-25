#!/bin/bash
# PostgreSQL 원격 접속 허용 (DBeaver 등에서 접속하려면 필요)
# 사용법: sudo ./scripts/enable_postgres_remote.sh

set -e

PG_VERSION=$(ls /etc/postgresql 2>/dev/null | head -1)
if [ -z "$PG_VERSION" ]; then
  echo "PostgreSQL이 설치되어 있지 않습니다. 먼저 setup_postgres.sh 를 실행하세요."
  exit 1
fi

CONF_DIR="/etc/postgresql/${PG_VERSION}/main"
POSTGRES_CONF="${CONF_DIR}/postgresql.conf"
HBA_CONF="${CONF_DIR}/pg_hba.conf"

echo "== PostgreSQL 원격 접속 설정 (${CONF_DIR}) =="

# 1) listen_addresses: 모든 인터페이스에서 수신
if grep -q "^#*listen_addresses" "$POSTGRES_CONF"; then
  sed -i "s/^#*listen_addresses.*/listen_addresses = '*'/" "$POSTGRES_CONF"
else
  echo "listen_addresses = '*'" >> "$POSTGRES_CONF"
fi
echo "  - listen_addresses = '*' 적용됨"

# 2) pg_hba.conf: 비밀번호로 원격 접속 허용 (IPv4)
if ! grep -q "host.*all.*all.*0.0.0.0/0" "$HBA_CONF"; then
  echo "host    all    all    0.0.0.0/0    scram-sha-256" >> "$HBA_CONF"
  echo "  - pg_hba.conf에 0.0.0.0/0 규칙 추가됨"
else
  echo "  - pg_hba.conf 규칙이 이미 있습니다"
fi

# 3) 재시작
systemctl restart postgresql
echo ""
echo "PostgreSQL 재시작 완료."
echo ""
echo "※ Lightsail 콘솔에서 반드시 포트 5432 를 열어주세요:"
echo "   인스턴스 → 네트워킹 → 방화벽 → 규칙 추가 → TCP 5432"
echo ""
echo "이후 DBeaver에서 호스트: 서버퍼블릭IP, 포트: 5432 로 접속하세요."
