#!/usr/bin/env bash
# 구글 클라우드 무료 서버(Debian/Ubuntu)에 봇을 설치하고 24시간 실행되게 만든다.
# 저장소 폴더 안에서 실행:  bash deploy/setup_server.sh
# 여러 번 실행해도 된다. 새 코드를 받은 뒤(git pull)에도 다시 실행하면 된다.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SERVICE=studybot
RUN_USER="$(id -un)"
cd "$APP_DIR"

echo "== 1/5 필요한 프로그램 설치 (python3-venv, git)"
sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-pip git >/dev/null

echo "== 2/5 메모리 보조(스왑 1GB) 확인"
# e2-micro는 메모리가 1GB라서, 설치할 때 모자라지 않게 디스크 1GB를 보조 메모리로 쓴다.
if ! grep -q "^/swapfile " /proc/swaps; then  # 이미 켜져 있으면 건너뛴다
  if [ ! -f /swapfile ]; then
    sudo fallocate -l 1G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile >/dev/null
  fi
  sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== 3/5 파이썬 라이브러리 설치"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "== 4/5 봇 토큰(.env) 확인"
# 디스코드 토큰은 '글자.글자.글자' 모양이다(영어·숫자·-·_만).
TOKEN_RE='^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$'
clean_token() {
  # 붙여 넣을 때 섞여 들어오는 보이지 않는 문자(붙여넣기 표시 ESC[200~, 줄바꿈 등)를 지운다.
  printf '%s' "$1" | sed -e 's/\x1b\[20[01]~//g' | tr -cd 'A-Za-z0-9._-'
}
CURRENT="$(sed -n 's/^DISCORD_TOKEN=//p' .env 2>/dev/null | head -n1 || true)"
CURRENT="$(clean_token "$CURRENT")"
if [[ ! "$CURRENT" =~ $TOKEN_RE ]]; then
  for try in 1 2 3; do
    echo "디스코드 봇 토큰을 붙여 넣고 Enter를 누르세요 (화면에 보이지 않아도 정상이에요):"
    read -rs RAW
    echo
    CURRENT="$(clean_token "$RAW")"
    if [[ "$CURRENT" =~ $TOKEN_RE ]]; then
      break
    fi
    echo "토큰 모양이 아니에요(글자.글자.글자). 개발자 포털에서 Copy 버튼으로 다시 복사해 주세요." >&2
    CURRENT=""
  done
  if [ -z "$CURRENT" ]; then
    exit 1
  fi
fi
umask 077
printf 'DISCORD_TOKEN=%s\nDB_PATH=data/study.db\n' "$CURRENT" > .env
chmod 600 .env
echo "토큰 확인 완료 (${#CURRENT}글자)"

echo "== 5/5 24시간 자동 실행 등록 (systemd 서비스 '$SERVICE')"
sudo tee /etc/systemd/system/$SERVICE.service >/dev/null <<EOF
[Unit]
Description=Discord study time bot
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/python -m studybot
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable $SERVICE >/dev/null 2>&1
sudo systemctl restart $SERVICE

sleep 8
if systemctl is-active --quiet $SERVICE; then
  echo
  echo "✅ 봇이 실행 중이에요. 서버를 꺼도(재부팅해도) 자동으로 다시 켜져요."
  echo "   최근 기록 보기:  sudo journalctl -u $SERVICE -n 30 --no-pager"
else
  echo
  echo "❌ 봇이 켜지지 않았어요. 아래 기록을 Claude에게 보여 주세요:" >&2
  sudo journalctl -u $SERVICE -n 30 --no-pager >&2
  exit 1
fi
