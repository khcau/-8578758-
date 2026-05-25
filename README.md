# LibreChat + freemodel.dev — деплой на Ubuntu 24

Готовый набор конфигов для развёртывания [LibreChat](https://github.com/danny-avila/LibreChat) на VDS с Ubuntu 24, подключённого к [freemodel.dev](https://freemodel.dev) через нативный Anthropic API (`https://cc.freemodel.dev`).

## Что в репо

| Файл | Зачем |
|---|---|
| `.env.template` | Шаблон переменных окружения для LibreChat |
| `librechat.yaml` | Конфиг UI LibreChat (включённые провайдеры, модели заголовков и т.п.) |
| `docker-compose.override.yml` | Оверрайд для подкладки `librechat.yaml` в контейнер |
| `deploy.sh` | Автоматический деплой одной командой |

## Быстрый старт (одной командой)

На свежем VDS Ubuntu 24:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/khcau/-8578758-.git ~/librechat-config
cd ~/librechat-config
chmod +x deploy.sh
./deploy.sh
```

Скрипт сам:
1. Поставит Docker
2. Склонирует LibreChat
3. Скопирует наши конфиги и сгенерит секреты
4. Откроет `.env` для вписывания твоего freemodel API key
5. Запустит контейнеры

После запуска — открой `http://IP_СЕРВЕРА:3080`, зарегистрируйся (первый аккаунт станет админом), и начинай чатиться.

---

## Ручная установка (если хочется контроля)

### 1. Подготовка сервера

```bash
sudo apt-get update -y
sudo apt-get upgrade -y
sudo apt-get install -y curl git ca-certificates gnupg
```

### 2. Установка Docker

```bash
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update -y
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER
newgrp docker
```

Проверка: `docker run --rm hello-world`

### 3. Клонирование LibreChat

```bash
git clone https://github.com/danny-avila/LibreChat.git ~/librechat
cd ~/librechat
```

### 4. Скачать наши конфиги

```bash
git clone https://github.com/khcau/-8578758-.git ~/librechat-config
cp ~/librechat-config/librechat.yaml ./librechat.yaml
cp ~/librechat-config/docker-compose.override.yml ./docker-compose.override.yml
cp ~/librechat-config/.env.template ./.env
```

### 5. Сгенерировать секреты и вставить в .env

```bash
echo "JWT_SECRET=$(openssl rand -hex 32)"
echo "JWT_REFRESH_SECRET=$(openssl rand -hex 32)"
echo "CREDS_KEY=$(openssl rand -hex 32)"
echo "CREDS_IV=$(openssl rand -hex 16)"
echo "MEILI_MASTER_KEY=$(openssl rand -hex 16)"
```

Скопируй эти значения в `.env` (заменив все `<СГЕНЕРИРОВАТЬ_...>`-плейсхолдеры).

### 6. Прописать ключ freemodel.dev

В `.env` найди строку:

```bash
ANTHROPIC_API_KEY=<ВПИСАТЬ_ТВОЙ_FREEMODEL_API_KEY>
```

И замени на твой ключ из дашборда freemodel.dev.

При желании поменяй список моделей в `ANTHROPIC_MODELS` — посмотри актуальные имена в дашборде freemodel.

### 7. Запуск

```bash
cd ~/librechat
docker compose up -d
```

Открой `http://IP_СЕРВЕРА:3080` → Sign Up → создай первого пользователя.

---

## После установки

### Отключить регистрацию посторонних

После создания своего аккаунта в `.env`:

```bash
ALLOW_REGISTRATION=false
```

И:

```bash
docker compose restart api
```

### HTTPS через Caddy (рекомендуется на VDS)

Если есть домен (например `chat.example.com`), добавь в `docker-compose.override.yml`:

```yaml
services:
  api:
    ports: []           # убираем прямой проброс 3080 наружу
    expose:
      - "3080"

  caddy:
    image: caddy:2-alpine
    container_name: librechat-caddy
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - caddy_data:/data
      - caddy_config:/config

volumes:
  caddy_data:
  caddy_config:
```

И рядом `Caddyfile`:

```
chat.example.com {
    reverse_proxy api:3080
}
```

Перезапуск:

```bash
docker compose up -d
```

Caddy сам получит TLS-сертификат от Let's Encrypt.

### Открыть порт в фаерволе

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
```

(Если не используешь Caddy и оставляешь голый 3080 — открой `sudo ufw allow 3080`.)

---

## Полезные команды

```bash
cd ~/librechat

docker compose ps              # статус
docker compose logs -f api     # логи бэка
docker compose logs -f client  # логи фронта
docker compose restart api     # рестарт после изменения .env
docker compose down            # остановить
docker compose pull && docker compose up -d  # обновить до свежей версии
```

---

## Если что-то не работает

1. **Логи API**: `docker compose logs -f api`. Там видно, какой URL и какие модели LibreChat пытается дёргать.
2. **Проверь `ANTHROPIC_REVERSE_PROXY`** — должен быть полный URL, заканчивающийся на `/v1/messages`.
3. **Проверь модели** — имена в `ANTHROPIC_MODELS` должны совпадать с теми, что freemodel реально поддерживает (смотри в их dashboard).
4. **401 Unauthorized** → ключ протух / неверный / тир выше t0 без подписки.
5. **404 Not Found** → URL не тот; freemodel native эндпоинт `https://cc.freemodel.dev`, а не `api.freemodel.dev` (последний — это OpenAI-формат).
