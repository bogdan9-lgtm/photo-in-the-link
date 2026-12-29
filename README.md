# Image Hosting Service

Навчальний сервіс для завантаження, зберігання та перегляду зображень.
Проєкт реалізує Python backend, PostgreSQL, Nginx і Docker Compose.

## Можливості

- завантаження зображень у форматах JPG, JPEG, PNG і GIF;
- обмеження розміру файлу до 5 МБ;
- перевірка реального формату зображення;
- збереження файлів у Docker volume;
- збереження метаданих у PostgreSQL;
- SHA-256 дедуплікація однакових файлів;
- сторінка списку зображень із пагінацією;
- видалення зображень через веб-інтерфейс або API;
- роздача зображень через Nginx;
- резервне копіювання PostgreSQL через `pg_dump`;
- локальний запуск через UV або повний запуск через Docker Compose.

## Технології

- Python 3.12;
- UV;
- Pillow;
- PostgreSQL 16;
- Nginx;
- Docker і Docker Compose.

## Структура проєкту

```text
.
├── backend/                 # Python backend і робота з PostgreSQL
├── backups/                 # Скрипти backup і restore
├── db/init.sql              # Ініціалізація таблиці images
├── frontend/                # HTML, CSS і JavaScript
├── images/                  # Локальна папка для зображень
├── app.py                   # Основний HTTP-сервіс
├── main.py                  # Точка входу
├── Dockerfile               # Multi-stage образ backend
├── compose.yml              # Основна конфігурація Docker Compose
├── compose.prod.yml         # Production-конфігурація
├── nginx.conf               # Конфігурація Nginx
└── pyproject.toml           # Залежності UV
```

> Основна конфігурація запуску — `compose.yml`.

## Швидкий запуск через Docker

Встановіть Docker Desktop/Docker Engine і Docker Compose, відкрийте термінал
у корені проєкту та виконайте:

```bash
docker compose up --build
```

Після запуску:

- веб-інтерфейс: `http://localhost:8080`;
- Python backend: `http://localhost:8000`;
- сторінка зображень: `http://localhost:8080/images-list`;
- API: `http://localhost:8080/api/images?page=1`.

Зупинити проєкт:

```bash
docker compose down
```

Зупинити проєкт та видалити named volumes:

```bash
docker compose down -v
```

## Локальний запуск із UV

UV є менеджером Python-залежностей проєкту.

```bash
uv sync --locked
uv run python main.py
```

Для повноцінної роботи локального backend потрібно окремо запустити PostgreSQL
та налаштувати змінні оточення `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`
і `DB_PASSWORD`.

Додати бібліотеку:

```bash
uv add назва-бібліотеки
```

## API і маршрути

| Маршрут | Метод | Опис |
| --- | --- | --- |
| `/` | GET | Головна сторінка |
| `/upload` | GET | Форма завантаження |
| `/upload` | POST | Завантаження одного зображення |
| `/api/upload` | POST | Завантаження зображення для frontend |
| `/images/<filename>` | GET | Роздача зображення через Nginx |
| `/images-list` | GET | Список зображень із пагінацією |
| `/api/images?page=N` | GET | JSON-список зображень |
| `/delete/<id>` | POST | Видалення запису та фізичного файлу |
| `/api/images/<id>` | DELETE | Видалення через API |

Приклад завантаження через curl:

```bash
curl -F "file=@photo.jpg" http://localhost:8080/api/upload
```

Успішна відповідь містить `id`, `filename` і `url`.

## База даних

Таблиця `images` зберігає:

- `id`;
- `filename`;
- `original_name`;
- `size`;
- `upload_time`;
- `file_type`;
- `image_hash`.

Таблиця створюється автоматично backend-процесом і SQL-скриптом
`db/init.sql`. Для `image_hash` створюється індекс.

## Дедуплікація

Перед збереженням вміст файлу перетворюється на SHA-256 хеш:

```python
hashlib.sha256(data).hexdigest()
```

Якщо такий хеш уже є в БД, backend не записує новий фізичний файл.
Новий рядок у таблиці посилається на вже існуючий `filename`.

Хеш від вмісту надійніше від назви або розміру файлу: однакові назви та
розміри можуть належати зовсім різним зображенням, а однаковий вміст
байтів завжди має однаковий хеш.

При видаленні запису перевіряється, чи інші записи посилаються на той самий
файл. Фізичний файл видаляється лише тоді, коли на нього більше не посилається
жодна мета-запис.

## Резервне копіювання PostgreSQL

Створити резервну копію вручну:

```bash
docker compose exec db pg_dump -U postgres images_db > backups/backup.sql
```

Або скористатися скриптом:

```bash
sh backups/backup.sh
```

Відновити базу даних:

```bash
docker compose exec -T db psql -U postgres images_db < backups/backup.sql
```

Папка `backups/` призначена для збереження файлів резервних копій.

## Docker volumes

- `images` — завантажені зображення;
- `db_data` — дані PostgreSQL.
