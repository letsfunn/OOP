import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch, MagicMock
import requests

from PyQt5.QtWidgets import QApplication
from models.books import PrintedBook, EBook
from models.entities import BookCopy, Reader
from storage.db import create_sqlite_engine
from storage.repository import LibraryRepository
from services.api_client import CatalogApiClient
from services.services import LibraryService
from ui.workers import CatalogSyncWorker, LocalAuditWorker
from exceptions.domain_errors import ExternalSyncError


_APP = QApplication.instance() or QApplication([])


class TestAsyncWorkersAndHttpApi(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_async.db"
        self.engine = create_sqlite_engine(self.db_path)
        self.service = LibraryService(repository=LibraryRepository(self.engine))

        self.service.add_book(PrintedBook("B-1", "Мастер и Маргарита", "Булгаков", 1940, 480, "3500.00"))
        self.service.add_copy(BookCopy("C-1", "B-1", "INV-001"))
        self.service.register_reader(Reader("R-1", "Алексей Смирнов", "alex@mail.ru"))

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    @staticmethod
    def _mock_response(status_code: int = 200, json_data=None, json_raises: bool = False):
        resp = MagicMock()
        resp.status_code = status_code
        if status_code >= 400:
            http_err = requests.HTTPError(f"{status_code} Error", response=resp)
            resp.raise_for_status.side_effect = http_err
        else:
            resp.raise_for_status.return_value = None

        if json_raises:
            resp.json.side_effect = ValueError("Invalid JSON")
        else:
            resp.json.return_value = json_data
        return resp

    def test_01_api_client_parses_valid_catalog(self):
        payload = {
            "source": "Test API",
            "catalog_version": "2.0",
            "items": [
                {
                    "book_id": "EXT-1",
                    "book_type": "EBook",
                    "title": "Clean Code",
                    "author": "Robert Martin",
                    "year": 2008,
                    "pages": 464,
                    "price": "3800.00",
                    "extra": "EPUB",
                    "copies": [{"copy_id": "EXT-C1", "inventory_number": "EXT-INV-1"}],
                }
            ],
        }
        with patch("services.api_client.requests.get", return_value=self._mock_response(200, payload)) as mock_get:
            client = CatalogApiClient(timeout=(2.0, 5.0))
            result = client.fetch_catalog("http://example.test/api/catalog")
            mock_get.assert_called_once_with("http://example.test/api/catalog", timeout=(2.0, 5.0))
            self.assertEqual(result["source"], "Test API")
            self.assertEqual(len(result["items"]), 1)

    def test_02_api_client_handles_http_500(self):
        with patch("services.api_client.requests.get", return_value=self._mock_response(500)):
            client = CatalogApiClient()
            with self.assertRaises(ExternalSyncError) as ctx:
                client.fetch_catalog("http://example.test/api/error")
            self.assertIn("500", str(ctx.exception))

    def test_03_api_client_handles_timeout(self):
        with patch("services.api_client.requests.get", side_effect=requests.Timeout("Read timed out")):
            client = CatalogApiClient(timeout=(1.0, 3.0))
            with self.assertRaises(ExternalSyncError) as ctx:
                client.fetch_catalog("http://example.test/api/slow")
            self.assertIn("ожидания", str(ctx.exception))

    def test_04_api_client_handles_network_error(self):
        with patch("services.api_client.requests.get", side_effect=requests.ConnectionError("Refused")):
            client = CatalogApiClient()
            with self.assertRaises(ExternalSyncError):
                client.fetch_catalog("http://127.0.0.1:9999/api")

    def test_05_api_client_handles_malformed_json(self):
        with patch("services.api_client.requests.get", return_value=self._mock_response(200, json_raises=True)):
            client = CatalogApiClient()
            with self.assertRaises(ExternalSyncError) as ctx:
                client.fetch_catalog("http://example.test/api/bad-json")
            self.assertIn("JSON", str(ctx.exception))

    def test_06_api_client_rejects_missing_fields_and_negative_price(self):
        bad_payload = {
            "source": "Bad Source",
            "items": [{"book_id": "EXT-2", "book_type": "PrintedBook", "title": "Test"}],
        }
        with patch("services.api_client.requests.get", return_value=self._mock_response(200, bad_payload)):
            with self.assertRaises(ExternalSyncError):
                CatalogApiClient().fetch_catalog("http://example.test/api")

        neg_price_payload = {
            "source": "Bad Source",
            "items": [
                {
                    "book_id": "EXT-2",
                    "book_type": "PrintedBook",
                    "title": "Test",
                    "author": "Author",
                    "year": 2020,
                    "pages": 100,
                    "price": "-50.00",
                }
            ],
        }
        with patch("services.api_client.requests.get", return_value=self._mock_response(200, neg_price_payload)):
            with self.assertRaises(ExternalSyncError):
                CatalogApiClient().fetch_catalog("http://example.test/api")

    def test_07_transactional_sync_persists_books_and_copies(self):
        validated = {
            "source": "External Catalog",
            "catalog_version": "1.0",
            "items": [
                {
                    "book_id": "EXT-10",
                    "book_type": "EBook",
                    "title": "Dune",
                    "author": "Frank Herbert",
                    "year": 1965,
                    "pages": 700,
                    "price": "4100.00",
                    "extra": "PDF",
                    "copies": [{"copy_id": "EXT-C10", "inventory_number": "EXT-INV-10", "condition": "Отличное"}],
                }
            ],
        }
        stats = self.service.apply_external_catalog(validated)
        self.assertEqual(stats, {"books_added": 1, "books_updated": 0, "copies_added": 1})
        self.assertIsInstance(self.service.get_book("EXT-10"), EBook)
        self.assertTrue(self.service.get_copy("EXT-C10").is_available)

        # Повторная синхронизация не создаёт дубликатов
        stats2 = self.service.apply_external_catalog(validated)
        self.assertEqual(stats2, {"books_added": 0, "books_updated": 1, "copies_added": 0})

    def test_08_transactional_sync_rolls_back_on_error(self):
        # Второй элемент нарушает уникальность inventory_number ('INV-001' уже занят C-1)
        payload = {
            "source": "Broken Batch",
            "items": [
                {
                    "book_id": "EXT-NEW",
                    "book_type": "PrintedBook",
                    "title": "Valid Book",
                    "author": "Author",
                    "year": 2021,
                    "pages": 200,
                    "price": "1500.00",
                    "extra": "Твердый",
                    "copies": [],
                },
                {
                    "book_id": "EXT-FAIL",
                    "book_type": "PrintedBook",
                    "title": "Broken Book",
                    "author": "Author",
                    "year": -10,  # вызовет ошибку CheckConstraint в БД
                    "pages": 200,
                    "price": "1500.00",
                    "extra": "Твердый",
                    "copies": [],
                },
            ],
        }
        with self.assertRaises(Exception):
            self.service.apply_external_catalog(payload)

        # Первая книга EXT-NEW не должна сохраниться из-за отката транзакции
        self.assertNotIn("EXT-NEW", self.service.books)

    def test_09_catalog_sync_worker_emits_signals_on_success(self):
        payload = {
            "source": "Mock HTTP",
            "catalog_version": "1.0",
            "items": [
                {
                    "book_id": "EXT-50",
                    "book_type": "PrintedBook",
                    "title": "Алгоритмы",
                    "author": "Кормен",
                    "year": 2013,
                    "pages": 1320,
                    "price": "7500.00",
                    "extra": "Твердый",
                    "copies": [],
                }
            ],
        }
        with patch("services.api_client.requests.get", return_value=self._mock_response(200, payload)):
            worker = CatalogSyncWorker("http://example.test/api", generation_id=7)
            finished_events = []
            progress_events = []
            done_called = []

            worker.finished.connect(lambda data, gen: finished_events.append((data, gen)))
            worker.progress.connect(lambda pct, msg: progress_events.append(pct))
            worker.done.connect(lambda: done_called.append(True))

            worker.run()

            self.assertEqual(len(finished_events), 1)
            self.assertEqual(finished_events[0][1], 7)
            self.assertEqual(progress_events[-1], 100)
            self.assertEqual(done_called, [True])

    def test_10_catalog_sync_worker_cancelled_ignores_result(self):
        payload = {
            "source": "Mock HTTP",
            "items": [
                {
                    "book_id": "EXT-99",
                    "book_type": "PrintedBook",
                    "title": "Книга",
                    "author": "Автор",
                    "year": 2020,
                    "pages": 100,
                    "price": "1000.00",
                }
            ],
        }
        with patch("services.api_client.requests.get", return_value=self._mock_response(200, payload)):
            worker = CatalogSyncWorker("http://example.test/api", generation_id=1)
            worker.cancel()

            finished_events = []
            worker.finished.connect(lambda data, gen: finished_events.append((data, gen)))
            worker.run()

            self.assertEqual(finished_events, [])
            self.assertNotIn("EXT-99", self.service.books)

    def test_11_local_audit_worker_calculates_overdue_and_emits_report(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        self.service.issue_copy("R-1", "C-1", issued_at=start)
        check_date = start.date() + timedelta(days=16)  # 2 дня просрочки = 200.00 тг

        worker = LocalAuditWorker(self.service, generation_id=3, step_delay=0.0, as_of_date=check_date)
        reports = []
        progress_steps = []
        worker.finished.connect(lambda rep, gen: reports.append((rep, gen)))
        worker.progress.connect(lambda pct, _: progress_steps.append(pct))

        worker.run()

        self.assertEqual(progress_steps, [20, 40, 60, 80, 100])
        self.assertEqual(len(reports), 1)
        rep, gen = reports[0]
        self.assertEqual(gen, 3)
        self.assertEqual(rep["overdue_updated"], 1)
        self.assertEqual(Decimal(rep["total_fines"]), Decimal("200.00"))

    def test_12_local_audit_worker_cancellation(self):
        worker = LocalAuditWorker(self.service, generation_id=4, step_delay=0.0)
        worker.cancel()
        reports = []
        worker.finished.connect(lambda rep, gen: reports.append(rep))
        worker.run()
        self.assertEqual(reports, [])


if __name__ == "__main__":
    unittest.main()