import json
import threading
import time
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import requests
from exceptions.domain_errors import ExternalSyncError


class CatalogApiClient:
    """Клиент внешнего HTTP-каталога с тайм-аутами и строгой валидацией ответа."""

    ALLOWED_BOOK_TYPES = {"PrintedBook", "EBook", "AudioBook"}

    def __init__(self, timeout: tuple[float, float] = (3.0, 8.0)):
        self.timeout = timeout

    def fetch_catalog(self, url: str) -> dict:
        """Выполняет GET-запрос, проверяет HTTP-код, парсит JSON и валидирует схему."""
        if not url or not url.strip():
            raise ExternalSyncError("URL внешнего API не может быть пустым.")

        try:
            response = requests.get(url.strip(), timeout=self.timeout)
            response.raise_for_status()
        except requests.Timeout as exc:
            raise ExternalSyncError(
                f"Превышено время ожидания ответа от сервера ({self.timeout[1]} сек): {exc}"
            ) from exc
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "HTTP Error"
            raise ExternalSyncError(f"Сервер вернул ошибку HTTP {status}: {exc}") from exc
        except requests.RequestException as exc:
            raise ExternalSyncError(f"Сетевая ошибка при обращении к API: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise ExternalSyncError(f"Ответ сервера содержит некорректный JSON: {exc}") from exc

        return self.validate_payload(payload)

    @classmethod
    def validate_payload(cls, payload: object) -> dict:
        """Валидирует структуру JSON-ответа и типы полей каждой книги."""
        if not isinstance(payload, dict):
            raise ExternalSyncError("Ожидается корневой JSON-объект (dict).")

        source = payload.get("source")
        if not isinstance(source, str) or not source.strip():
            raise ExternalSyncError("В ответе API отсутствует обязательное строковое поле 'source'.")

        items = payload.get("items")
        if not isinstance(items, list) or len(items) == 0:
            raise ExternalSyncError("В ответе API отсутствует непустой список 'items'.")

        validated_items: list[dict] = []
        required_fields = ("book_id", "book_type", "title", "author", "year", "pages", "price")

        for idx, raw in enumerate(items, start=1):
            if not isinstance(raw, dict):
                raise ExternalSyncError(f"Элемент #{idx} в 'items' не является объектом.")

            for field in required_fields:
                if field not in raw or raw[field] is None:
                    raise ExternalSyncError(
                        f"В записи #{idx} отсутствует обязательное поле '{field}'."
                    )

            book_id = str(raw["book_id"]).strip()
            book_type = str(raw["book_type"]).strip()
            title = str(raw["title"]).strip()
            author = str(raw["author"]).strip()

            if not book_id or not title or not author:
                raise ExternalSyncError(f"В записи #{idx} пустые поля book_id, title или author.")
            if book_type not in cls.ALLOWED_BOOK_TYPES:
                raise ExternalSyncError(
                    f"В записи #{idx} недопустимый тип книги '{book_type}'."
                )

            year = raw["year"]
            pages = raw["pages"]
            if isinstance(year, bool) or not isinstance(year, int) or year <= 0:
                raise ExternalSyncError(f"В записи #{idx} некорректный год издания: {year}")
            if isinstance(pages, bool) or not isinstance(pages, int) or pages <= 0:
                raise ExternalSyncError(f"В записи #{idx} некорректное число страниц: {pages}")

            try:
                price = Decimal(str(raw["price"])).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ExternalSyncError(f"В записи #{idx} некорректная цена: {raw['price']}") from exc

            if price < Decimal("0"):
                raise ExternalSyncError(f"В записи #{idx} цена не может быть отрицательной.")

            raw_copies = raw.get("copies", [])
            if not isinstance(raw_copies, list):
                raise ExternalSyncError(f"В записи #{idx} поле 'copies' должно быть списком.")

            validated_copies: list[dict] = []
            for c_idx, c_raw in enumerate(raw_copies, start=1):
                if not isinstance(c_raw, dict) or "copy_id" not in c_raw or "inventory_number" not in c_raw:
                    raise ExternalSyncError(
                        f"В записи #{idx} экземпляр #{c_idx} не содержит 'copy_id' и 'inventory_number'."
                    )
                validated_copies.append(
                    {
                        "copy_id": str(c_raw["copy_id"]).strip(),
                        "inventory_number": str(c_raw["inventory_number"]).strip(),
                        "condition": str(c_raw.get("condition", "Отличное")).strip() or "Отличное",
                    }
                )

            extra_val = raw.get("extra")
            if extra_val is None:
                extra_val = (
                    "Твердый"
                    if book_type == "PrintedBook"
                    else ("PDF" if book_type == "EBook" else 10.0)
                )

            validated_items.append(
                {
                    "book_id": book_id,
                    "book_type": book_type,
                    "title": title,
                    "author": author,
                    "year": year,
                    "pages": pages,
                    "price": str(price),
                    "extra": extra_val,
                    "copies": validated_copies,
                }
            )

        return {
            "source": source.strip(),
            "catalog_version": str(payload.get("catalog_version", "1.0")),
            "items": validated_items,
        }


class _CatalogMockHandler(BaseHTTPRequestHandler):
    """Локальный тестовый HTTP-обработчик для демонстрации сценариев ПР №10."""

    SAMPLE_RESPONSE = {
        "source": "Республиканский библиотечный коллектор (REST API)",
        "catalog_version": "2026.12",
        "items": [
            {
                "book_id": "EXT-101",
                "book_type": "PrintedBook",
                "title": "Путь Абая",
                "author": "Мухтар Ауэзов",
                "year": 1942,
                "pages": 612,
                "price": "4500.00",
                "extra": "Твердый",
                "copies": [
                    {"copy_id": "EXT-C-101", "inventory_number": "EXT-INV-101", "condition": "Отличное"},
                    {"copy_id": "EXT-C-102", "inventory_number": "EXT-INV-102", "condition": "Отличное"},
                ],
            },
            {
                "book_id": "EXT-102",
                "book_type": "EBook",
                "title": "Чистый код",
                "author": "Роберт Мартин",
                "year": 2008,
                "pages": 464,
                "price": "3800.00",
                "extra": "EPUB",
                "copies": [
                    {"copy_id": "EXT-C-103", "inventory_number": "EXT-INV-103", "condition": "Отличное"},
                ],
            },
            {
                "book_id": "EXT-103",
                "book_type": "AudioBook",
                "title": "Солярис",
                "author": "Станислав Лем",
                "year": 1961,
                "pages": 288,
                "price": "2900.00",
                "extra": 9.5,
                "copies": [
                    {"copy_id": "EXT-C-104", "inventory_number": "EXT-INV-104", "condition": "Хорошее"},
                ],
            },
        ],
    }

    def do_GET(self) -> None:
        if self.path == "/api/catalog":
            self._send_json(200, self.SAMPLE_RESPONSE)
        elif self.path == "/api/catalog/slow":
            time.sleep(5.5)
            self._send_json(200, self.SAMPLE_RESPONSE)
        elif self.path == "/api/catalog/error":
            self._send_json(500, {"error": "Internal Server Error"})
        elif self.path == "/api/catalog/bad-json":
            body = b"{broken_json: [1, 2,"
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/catalog/missing-fields":
            self._send_json(200, {"source": "Broken Feed", "items": [{"title": "Без ID и цены"}]})
        else:
            self._send_json(404, {"error": "Not Found"})

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        # Подавляем лишний вывод HTTP-логов в консоль
        return


class LocalCatalogTestServer:
    """Управляемый локальный HTTP-сервер в отдельном фоновом потоке."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765):
        self.host = host
        self.port = port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        if self._server is not None:
            return
        self._server = ThreadingHTTPServer((self.host, self.port), _CatalogMockHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
            self._thread = None