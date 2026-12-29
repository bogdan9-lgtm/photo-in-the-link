"""PostgreSQL helpers for image metadata."""

import os
from contextlib import contextmanager

import psycopg2
from psycopg2.pool import ThreadedConnectionPool


def database_config() -> dict[str, str]:
    return {
        "host": os.getenv("DB_HOST", "db"),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.getenv("DB_NAME", "images_db"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "password"),
    }


pool: ThreadedConnectionPool | None = None


def initialize_database() -> None:
    global pool
    pool = ThreadedConnectionPool(minconn=1, maxconn=10, **database_config())
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS images (
                    id SERIAL PRIMARY KEY,
                    filename TEXT NOT NULL UNIQUE,
                    original_name TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    upload_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    file_type TEXT NOT NULL,
                    image_hash TEXT
                )
                """
            )
            cursor.execute("ALTER TABLE images ADD COLUMN IF NOT EXISTS image_hash TEXT")
            cursor.execute(
                "ALTER TABLE images DROP CONSTRAINT IF EXISTS images_filename_key"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS images_image_hash_idx ON images (image_hash)"
            )


@contextmanager
def connection():
    if pool is None:
        raise RuntimeError("База даних не ініціалізована")
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def store_upload(
    image_hash: str,
    original_name: str,
    size: int,
    file_type: str,
    save_file,
) -> tuple[int, str, bool]:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (image_hash,),
            )
            cursor.execute(
                """
                SELECT id, filename
                FROM images
                WHERE image_hash = %s
                ORDER BY id
                LIMIT 1
                """,
                (image_hash,),
            )
            existing = cursor.fetchone()
            if existing:
                filename = str(existing[1])
                created = False
            else:
                filename = save_file()
                created = True
            cursor.execute(
                """
                INSERT INTO images (
                    filename, original_name, size, file_type, image_hash
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (filename, original_name, size, file_type, image_hash),
            )
            return int(cursor.fetchone()[0]), filename, created


def list_images(page: int, per_page: int = 10) -> tuple[list[dict], int]:
    offset = (page - 1) * per_page
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM images")
            total = int(cursor.fetchone()[0])
            cursor.execute(
                """
                SELECT id, filename, original_name, size, upload_time, file_type
                FROM images
                ORDER BY upload_time DESC
                LIMIT %s OFFSET %s
                """,
                (per_page, offset),
            )
            rows = cursor.fetchall()
    items = [
        {
            "id": row[0],
            "filename": row[1],
            "original_name": row[2],
            "size": row[3],
            "size_kb": round(row[3] / 1024, 1),
            "upload_time": row[4].strftime("%Y-%m-%d %H:%M:%S"),
            "file_type": row[5],
            "url": f"/images/{row[1]}",
        }
        for row in rows
    ]
    return items, total


def get_image(image_id: int) -> dict | None:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, filename FROM images WHERE id = %s",
                (image_id,),
            )
            row = cursor.fetchone()
    if row is None:
        return None
    return {"id": row[0], "filename": row[1]}


def delete_metadata(image_id: int) -> dict | None:
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT filename FROM images WHERE id = %s", (image_id,))
            row = cursor.fetchone()
            if row is None:
                return None

            filename = str(row[0])
            cursor.execute("DELETE FROM images WHERE id = %s", (image_id,))
            cursor.execute(
                "SELECT 1 FROM images WHERE filename = %s LIMIT 1",
                (filename,),
            )
            return {
                "id": image_id,
                "filename": filename,
                "delete_file": cursor.fetchone() is None,
            }
