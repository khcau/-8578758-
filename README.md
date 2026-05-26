# ShopVDS Mail Bot

Telegram-бот для управления почтовыми ящиками на хостинге ShopVDS (ISPmanager).

## Возможности

- **➕ Создание ящиков** — генерация случайных email:password, создание через ISPmanager API
- **📧 Список ящиков** — просмотр всех ящиков с паролями
- **📥 Входящие** — чтение писем через IMAP, просмотр текста и вложений
- **🔑 Управление паролями** — смена на свой или генерация случайного
- **❌ Удаление ящиков** — удаление через ISPmanager API
- **🔔 Уведомления** — фоновая проверка новых писем с push в Telegram
- **📦 Массовое создание** — создать 5/10/20 ящиков одной кнопкой
- **📤 Экспорт** — выгрузка всех email:password в текстовый файл
- **📨 Пересылка** — настройка форварда писем
- **💬 Автоответчик** — настройка автоответа через ISPmanager API
- **📊 Статистика** — количество ящиков и информация о сервере

## Требования

- Python 3.11+
- Хостинг на ShopVDS с панелью ISPmanager
- Telegram Bot Token (от [@BotFather](https://t.me/BotFather))

## Установка

### 1. Клонируйте репозиторий

```bash
git clone <repo-url>
cd shopvds-mail-bot
```

### 2. Установите зависимости

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Настройте конфигурацию

```bash
cp .env.example .env
nano .env
```

Заполните все поля в `.env`:

| Переменная | Описание |
|-----------|----------|
| `BOT_TOKEN` | Токен Telegram-бота от @BotFather |
| `ADMIN_IDS` | Telegram ID пользователей с доступом (через запятую) |
| `ISP_URL` | URL панели ISPmanager (например `https://s123.shopvds.ru:1500`) |
| `ISP_USER` | Логин ISPmanager |
| `ISP_PASSWORD` | Пароль ISPmanager |
| `ISP_SSL_VERIFY` | `true`/`false`. По умолчанию `true`. Выключайте только если у панели самоподписной сертификат |
| `ISP_TIMEOUT` | Таймаут HTTP-запросов к ISPmanager, сек (по умолчанию 30) |
| `MAIL_SERVER` | Адрес IMAP-сервера. **Часто это НЕ тот же хост, что панель** — посмотрите в ISPmanager → Почта → Почтовые ящики |
| `IMAP_PORT` | Порт IMAP (по умолчанию 993) |
| `IMAP_SSL_VERIFY` | `true`/`false`. По умолчанию `true`. Выключайте только при самоподписном сертификате |
| `IMAP_TIMEOUT` | Сокетный таймаут IMAP, сек (по умолчанию 15). Без него Errno 110 ждёт ~127 сек |
| `DOMAINS` | (Опционально) Список доменов через запятую. **Если не задано — бот автоматически берёт все почтовые домены из ISPmanager.** Если задано — работает как allowlist: показываются только перечисленные домены. Имена должны совпадать с разделом «Почта → Почтовые домены» в ISPmanager |
| `CHECK_INTERVAL` | Интервал проверки новых писем в секундах (по умолчанию 300) |

### Диагностика: в боте виден только один домен (или не тот список)

Бот тянет список доменов через ISPmanager-функцию `emaildomain` — это
именно почтовые домены, а не веб/DNS-домены.

1. Если `DOMAINS` в `.env` не пустой — он работает как allowlist. Удалите
   строку или поставьте `DOMAINS=` без значения, чтобы бот показал всё, что есть в ISPmanager.
2. Откройте ISPmanager → **Почта → Почтовые домены**. Только домены оттуда
   доступны для создания ящиков. Если там один домен — добавьте остальные.
3. У созданного домена проверьте, что включён почтовый сервис (галочка/тумблер «Почта»).
4. Если ISP возвращает домены, а попытка создать ящик падает с ошибкой —
   значит для этого домена не настроена почта в самом ISPmanager.

### Диагностика: Errno 110 / Connection timed out на «Входящие»

Это TCP-таймаут к `MAIL_SERVER:993`. Что делать:

1. С машины, на которой запущен бот: `nc -vz $MAIL_SERVER 993` или `openssl s_client -connect $MAIL_SERVER:993`.
2. Если виснет — IMAP-порт фильтруется / хост указан неверно. Сверьтесь с ISPmanager: раздел «Почта» обычно показывает корректный IMAP-хост.
3. На некоторых тарифах ShopVDS IMAP надо отдельно включить в панели.
4. В новых версиях бот завершает попытку через `IMAP_TIMEOUT` секунд (15 по умолчанию) и показывает подсказку о проверке `MAIL_SERVER`.

### 4. Запустите бота

```bash
python main.py
```

### Запуск через systemd (рекомендуется)

```bash
sudo nano /etc/systemd/system/mailbot.service
```

```ini
[Unit]
Description=ShopVDS Mail Bot
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/path/to/shopvds-mail-bot
ExecStart=/path/to/shopvds-mail-bot/.venv/bin/python main.py
Restart=always
RestartSec=10
EnvironmentFile=/path/to/shopvds-mail-bot/.env

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mailbot
```

## Структура проекта

```
shopvds-mail-bot/
├── main.py              # Точка входа
├── requirements.txt     # Зависимости
├── .env.example         # Шаблон конфигурации
├── bot/
│   ├── __init__.py
│   ├── config.py        # Конфигурация из .env
│   ├── database.py      # SQLite — хранение ящиков и настроек
│   ├── handlers.py      # Обработчики команд и кнопок
│   ├── imap_client.py   # Чтение почты через IMAP
│   ├── ispmanager.py    # API ISPmanager
│   ├── keyboards.py     # Inline-клавиатуры
│   ├── notifier.py      # Фоновая проверка новых писем
│   └── utils.py         # Утилиты (генерация паролей и т.д.)
└── data/
    └── bot.db           # SQLite база (создаётся автоматически)
```

## Команды бота

- `/start` — запуск бота и главное меню
- `/menu` — показать главное меню

## Безопасность

- Доступ к боту ограничен по `ADMIN_IDS`
- Пароли хранятся в локальной SQLite базе
- SSL-соединение с ISPmanager и IMAP
- Файл `.env` с секретами исключён из git
