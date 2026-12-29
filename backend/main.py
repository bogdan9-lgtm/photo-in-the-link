#!/usr/bin/env python3
"""HTTP image hosting service."""

import hashlib
import io
import json
import logging
import os
import uuid
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
from urllib.parse import parse_qs, urlparse

from PIL import Image, UnidentifiedImageError
from backend import db

IMAGE_DIRECTORY = Path(os.getenv("IMAGE_DIRECTORY", "/images"))
LOG_DIRECTORY = Path(os.getenv("LOG_DIRECTORY", "/logs"))
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "GIF": ".gif"}


class ExactLogFormatter(logging.Formatter):
    def format(self, record):
        level = "Успіх" if record.levelno <= logging.INFO else "Помилка"
        message = record.getMessage()
        return f"[{self.formatTime(record, '%Y-%m-%d %H:%M:%S')}] {level}: {message}"


def configure_logging() -> None:
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(LOG_DIRECTORY / "app.log", encoding="utf-8")
    handler.setFormatter(ExactLogFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def send_text(handler: BaseHTTPRequestHandler, status: int, message: str) -> None:
    body = message.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def extract_upload(raw_request: bytes, content_type: str) -> tuple[str, bytes]:
    if not content_type.lower().startswith("multipart/form-data"):
        raise ValueError("Очікується multipart/form-data")

    message = BytesParser(policy=default).parsebytes(
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode()
        + raw_request
    )
    if not message.is_multipart():
        raise ValueError("Запит не містить файл")

    files = [
        part
        for part in message.iter_parts()
        if part.get_filename() is not None
    ]
    if len(files) != 1:
        raise ValueError("Потрібно надіслати рівно один файл")

    part = files[0]
    payload = part.get_payload(decode=True)
    if payload is None:
        raise ValueError("Файл порожній")
    return part.get_filename() or "", payload


def validate_image(filename: str, content: bytes) -> str:
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Розмір файлу перевищує 5 МБ")

    supplied_suffix = Path(filename).suffix.lower()
    if supplied_suffix not in {".jpg", ".jpeg", ".png", ".gif"}:
        raise ValueError("Непідтримуваний формат файлу")

    try:
        with Image.open(io.BytesIO(content)) as image:
            image.verify()
            image_format = image.format
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("Файл не є коректним зображенням") from error

    if image_format not in ALLOWED_FORMATS:
        raise ValueError("Непідтримований формат зображення")

    if supplied_suffix not in (ALLOWED_FORMATS[image_format], ".jpeg"):
        raise ValueError("Розширення файлу не відповідає його вмісту")
    return ALLOWED_FORMATS[image_format]


def save_image(content: bytes, extension: str) -> tuple[str, Path]:
    IMAGE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    for _ in range(10):
        name = f"{uuid.uuid4().hex}{extension}"
        destination = IMAGE_DIRECTORY / name
        try:
            with destination.open("xb") as output:
                output.write(content)
            return name, destination
        except FileExistsError:
            continue
    raise RuntimeError("Не вдалося створити унікальне ім'я")


def remove_image(image_id: int) -> None:
    record = db.delete_metadata(image_id)
    if record is None:
        raise LookupError("Зображення не знайдено")
    path = IMAGE_DIRECTORY / record["filename"]
    if record["delete_file"] and path.exists():
        path.unlink()
    logging.info("зображення %s видалено", record["filename"])


def image_list_html(items: list[dict], page: int, pages: int) -> str:
    rows = "".join(
        f"<tr><td><a href=\"{item['url']}\">{item['filename']}</a></td>"
        f"<td>{item['original_name']}</td><td>{item['size_kb']} КБ</td>"
        f"<td>{item['upload_time']}</td><td>{item['file_type']}</td>"
        f"<td><form method=\"post\" action=\"/delete/{item['id']}\">"
        f"<button type=\"submit\">Видалити</button></form></td></tr>"
        for item in items
    )
    if not rows:
        rows = '<tr><td colspan="6">Немає завантажених зображень</td></tr>'
    previous = f'<a href="/images-list?page={page - 1}">Попередня сторінка</a>' if page > 1 else ""
    next_page = f'<a href="/images-list?page={page + 1}">Наступна сторінка</a>' if page < pages else ""
    return f"""<!doctype html><html lang="uk"><head><meta charset="utf-8">
<title>Зображення</title><link rel="stylesheet" href="/static/style.css"></head>
<body><h1>Завантажені зображення</h1><table><thead><tr><th>Назва файлу</th>
<th>Оригінальна назва</th><th>Розмір</th><th>Дата</th><th>Тип</th><th></th></tr></thead>
<tbody>{rows}</tbody></table><nav>{previous} {next_page}</nav></body></html>"""


class ImageRequestHandler(BaseHTTPRequestHandler):
    server_version = "ImageHost/1.0"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path == "/":
            self._home()
        elif path == "/upload":
            self._upload_form()
        elif path == "/images-list":
            self._images_list(parsed)
        elif path.startswith("/api/images"):
            self._api_images(parsed)
        else:
            send_text(self, 404, json.dumps({"error": "Маршрут не знайдено"}, ensure_ascii=False))

    def do_POST(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path.startswith("/delete/"):
            try:
                remove_image(int(path[len("/delete/"):]))
            except LookupError as error:
                send_text(self, 404, json.dumps({"error": str(error)}, ensure_ascii=False))
            except (ValueError, OSError) as error:
                logging.error("помилка видалення зображення: %s", error)
                send_text(self, 500, json.dumps({"error": "Не вдалося видалити зображення"}, ensure_ascii=False))
            else:
                self.send_response(303)
                self.send_header("Location", "/images-list")
                self.end_headers()
            return
        if path not in {"/upload", "/api/upload"}:
            send_text(self, 404, json.dumps({"error": "Маршрут не знайдено"}, ensure_ascii=False))
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            send_text(self, 400, json.dumps({"error": "Некоректний Content-Length"}, ensure_ascii=False))
            return

        if content_length <= 0 or content_length > MAX_UPLOAD_BYTES + 1024 * 1024:
            send_text(self, 400, json.dumps({"error": "Некоректний або занадто великий запит"}, ensure_ascii=False))
            return

        raw_request = self.rfile.read(content_length)
        try:
            filename, content = extract_upload(raw_request, self.headers.get("Content-Type", ""))
            extension = validate_image(filename, content)
            image_hash = hashlib.sha256(content).hexdigest()
            name = ""
            created = False
            try:
                def save_new_file() -> str:
                    name, _ = save_image(content, extension)
                    return name

                _, name, created = db.store_upload(
                    image_hash,
                    filename,
                    len(content),
                    extension.lstrip("."),
                    save_new_file,
                )
            except Exception as error:
                if name:
                    (IMAGE_DIRECTORY / name).unlink(missing_ok=True)
                logging.error("не вдалося зберегти метадані %s: %s", filename, error)
                send_text(self, 500, json.dumps({"error": "Помилка збереження метаданих"}, ensure_ascii=False))
                return
            link = f"/images/{name}"
            if created:
                logging.info("зображення %s завантажено як %s", filename, name)
            else:
                logging.info("дублікат зображення %s використає %s", filename, name)
            send_text(
                self,
                201,
                json.dumps(
                    {"id": name, "filename": name, "url": link},
                    ensure_ascii=False,
                ),
            )
        except (ValueError, RuntimeError) as error:
            logging.error("%s", error)
            send_text(self, 400, json.dumps({"error": str(error)}, ensure_ascii=False))

    def do_DELETE(self) -> None:
        path = unquote(urlparse(self.path).path)
        prefix = "/api/images/"
        if not path.startswith(prefix):
            send_text(self, 404, json.dumps({"error": "Маршрут не знайдено"}, ensure_ascii=False))
            return
        try:
            remove_image(int(path[len(prefix):]))
        except LookupError as error:
            send_text(self, 404, json.dumps({"error": str(error)}, ensure_ascii=False))
            return
        except (ValueError, OSError) as error:
            logging.error("помилка видалення зображення: %s", error)
            send_text(self, 500, json.dumps({"error": "Не вдалося видалити зображення"}, ensure_ascii=False))
            return
        send_text(self, 200, json.dumps({"deleted": True}))

    def _api_images(self, parsed) -> None:
        try:
            page = max(1, int(parse_qs(parsed.query).get("page", ["1"])[0]))
        except ValueError:
            page = 1
        try:
            items, total = db.list_images(page)
            pages = max(1, (total + 9) // 10)
            send_text(self, 200, json.dumps({
                "items": items,
                "total": total,
                "page": page,
                "pages": pages,
            }, ensure_ascii=False))
        except Exception as error:
            logging.error("помилка читання списку зображень: %s", error)
            send_text(self, 500, json.dumps({"error": "Помилка читання бази даних"}, ensure_ascii=False))

    def _images_list(self, parsed) -> None:
        try:
            page = max(1, int(parse_qs(parsed.query).get("page", ["1"])[0]))
        except ValueError:
            page = 1
        try:
            items, total = db.list_images(page)
            pages = max(1, (total + 9) // 10)
            body = image_list_html(items, page, pages).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as error:
            logging.error("помилка читання списку зображень: %s", error)
            send_text(self, 500, json.dumps({"error": "Помилка читання бази даних"}, ensure_ascii=False))

    def _home(self) -> None:
        page = """<!doctype html>
<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Сервіс зображень</title></head><body>
<h1>Сервіс зберігання зображень</h1>
<p>Завантажуйте JPG, PNG або GIF файли розміром до 5 МБ.</p>
<p><a href="/upload">Завантажити зображення</a></p>
</body></html>"""
        self._send_html(200, page)

    def _upload_form(self) -> None:
        page = """<!doctype html>
<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Завантаження</title></head><body>
<h1>Завантажити зображення</h1>
<form action="/upload" method="post" enctype="multipart/form-data">
<input type="file" name="image" accept=".jpg,.jpeg,.png,.gif" required>
<button type="submit">Надіслати</button>
</form></body></html>"""
        self._send_html(200, page)

    def _send_html(self, status: int, page: str) -> None:
        body = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        logging.info("HTTP %s", format % args)


def main() -> None:
    configure_logging()
    IMAGE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    db.initialize_database()
    server = ThreadingHTTPServer(("0.0.0.0", 8000), ImageRequestHandler)
    logging.info("сервер запущено на порту 8000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
