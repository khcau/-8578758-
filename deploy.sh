#!/usr/bin/env bash
#
# Скрипт первичной установки LibreChat + freemodel.dev на Ubuntu 24
# Запускать от имени обычного юзера с sudo (НЕ из-под root)
#
set -euo pipefail

REPO_DIR="$HOME/librechat"
THIS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> [1/6] Обновляем систему"
sudo apt-get update -y
sudo apt-get upgrade -y

echo "==> [2/6] Ставим Docker (если ещё нет)"
if ! command -v docker >/dev/null 2>&1; then
  sudo apt-get install -y ca-certificates curl gnupg
  sudo install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  sudo chmod a+r /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
  sudo apt-get update -y
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER"
  echo "    Docker установлен. ВАЖНО: после первого запуска скрипта надо сделать logout/login (или 'newgrp docker')."
fi

echo "==> [3/6] Клонируем LibreChat в $REPO_DIR"
if [ ! -d "$REPO_DIR" ]; then
  git clone https://github.com/danny-avila/LibreChat.git "$REPO_DIR"
else
  echo "    Уже клонирован, обновляю."
  (cd "$REPO_DIR" && git pull --ff-only)
fi

echo "==> [4/6] Копируем кастомные конфиги в $REPO_DIR"
cp -v "$THIS_DIR/librechat.yaml" "$REPO_DIR/librechat.yaml"
cp -v "$THIS_DIR/docker-compose.override.yml" "$REPO_DIR/docker-compose.override.yml"

if [ ! -f "$REPO_DIR/.env" ]; then
  cp -v "$THIS_DIR/.env.template" "$REPO_DIR/.env"
  echo
  echo "==> [5/6] Генерирую секреты в .env"
  JWT_SECRET=$(openssl rand -hex 32)
  JWT_REFRESH_SECRET=$(openssl rand -hex 32)
  CREDS_KEY=$(openssl rand -hex 32)
  CREDS_IV=$(openssl rand -hex 16)
  MEILI_MASTER_KEY=$(openssl rand -hex 16)
  sed -i "s|<СГЕНЕРИРОВАТЬ_openssl_rand_-hex_32>|placeholder|" "$REPO_DIR/.env" || true
  # подставляем по очереди (по первому вхождению)
  sed -i "0,/JWT_SECRET=.*/s||JWT_SECRET=$JWT_SECRET|" "$REPO_DIR/.env"
  sed -i "0,/JWT_REFRESH_SECRET=.*/s||JWT_REFRESH_SECRET=$JWT_REFRESH_SECRET|" "$REPO_DIR/.env"
  sed -i "0,/CREDS_KEY=.*/s||CREDS_KEY=$CREDS_KEY|" "$REPO_DIR/.env"
  sed -i "0,/CREDS_IV=.*/s||CREDS_IV=$CREDS_IV|" "$REPO_DIR/.env"
  sed -i "0,/MEILI_MASTER_KEY=.*/s||MEILI_MASTER_KEY=$MEILI_MASTER_KEY|" "$REPO_DIR/.env"
  echo
  echo "    .env создан. ОТКРОЙ его и вставь свой ANTHROPIC_API_KEY (это ключ от freemodel.dev):"
  echo "      nano $REPO_DIR/.env"
  echo
  read -rp "    Открыть сейчас в nano? [y/N] " yn
  if [[ "$yn" =~ ^[Yy]$ ]]; then
    nano "$REPO_DIR/.env"
  fi
else
  echo "==> [5/6] .env уже существует — пропускаю генерацию секретов."
fi

echo "==> [6/6] Запускаем LibreChat"
cd "$REPO_DIR"
docker compose up -d

echo
echo "============================================================"
echo "  Готово!"
echo "  Открой в браузере:  http://<IP_СЕРВЕРА>:3080"
echo "  Логи:               cd $REPO_DIR && docker compose logs -f api"
echo "  Стоп:               cd $REPO_DIR && docker compose down"
echo "  Перезапуск:         cd $REPO_DIR && docker compose restart"
echo "============================================================"
