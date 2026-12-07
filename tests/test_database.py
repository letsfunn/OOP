import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from sqlalchemy import text

from models.books import PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader
from storage.db import create_sqlite_engine
from storage.repository import LibraryRepository
from storage.json_repository import JsonRepository
from services.services import LibraryService
from exceptions.domain_errors import (
    BookNotAvailableError,
    DuplicateReturnError,
    DuplicateEntityError,
    EntityInUseError,
    EntityNotFoundError,
)


class TestSqliteOrmAndTransactions(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_library.db"
        self.json_path = Path(self.temp_dir.name) / "seed.json"
        self.backup_path = Path(self.temp_dir.name) / "backup.json"

        self.engine = create_sqlite_engine(self.db_path)
        self.repo = LibraryRepository(self.engine)
        self.json_repo = JsonRepository(self.json_path, self.backup_path)
        self.service = LibraryService(repository=self.repo, json_repository=self.json_repo)

        self.service.add_book(PrintedBook("B-1", "Мастер и Маргарита", "Булгаков", 1940, 480, "3500.00"))
        self.service.add_book(EBook("B-2", "1984", "Оруэлл", 1949, 320, "2200.00", "EPUB"))
        self.service.add_book(AudioBook("B-3", "Война и мир", "Толстой", 1869, 1225, "4800.00", 30.0))

        self.service.add_copy(BookCopy("C-1", "B-1", "INV-001"))
        self.service.add_copy(BookCopy("C-2", "B-1", "INV-002"))
        self.service.add_copy(BookCopy("C-3", "B-2", "INV-003"))

        self.service.register_reader(Reader("R-1", "Алексей Смирнов", "alex@mail.ru"))
        self.service.register_reader(Reader("R-2", "Мария Иванова", "maria@mail.ru"))

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_pragma_foreign_keys_enabled(self):
        with self.engine.connect() as conn:
            fk_status = conn.execute(text("PRAGMA foreign_keys")).scalar()
        self.assertEqual(fk_status, 1)

    def test_02_persistence_after_restart(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        loan = self.service.issue_copy("R-1", "C-1", issued_at=start)
        self.engine.dispose()

        # Повторное подключение к тому же SQLite-файлу
        restarted_engine = create_sqlite_engine(self.db_path)
        restarted_service = LibraryService(repository=LibraryRepository(restarted_engine))
        try:
            self.assertIsInstance(restarted_service.get_book("B-2"), EBook)
            self.assertFalse(restarted_service.get_copy("C-1").is_available)
            self.assertIn(loan.entity_id, restarted_service.get_reader("R-1").active_loan_ids)
            self.assertEqual(len(restarted_service.operation_logs), 1)
        finally:
            restarted_engine.dispose()

    def test_03_orm_join_query(self):
        self.service.issue_copy("R-1", "C-1")
        joined = self.service.get_loans_joined()
        self.assertEqual(len(joined), 1)
        self.assertEqual(joined[0]["reader_name"], "Алексей Смирнов")
        self.assertEqual(joined[0]["book_title"], "Мастер и Маргарита")
        self.assertEqual(joined[0]["inventory_number"], "INV-001")

    def test_04_orm_group_by_count_and_sum(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        loan = self.service.issue_copy("R-1", "C-1", issued_at=start)
        self.service.return_copy(loan.entity_id, returned_at=start + timedelta(days=17))  # 300.00 штраф

        stats = {row["book_id"]: row for row in self.service.get_grouped_book_stats()}
        self.assertEqual(stats["B-1"]["copies_count"], 2)
        self.assertEqual(stats["B-1"]["loans_count"], 1)
        self.assertEqual(stats["B-1"]["total_fines"], Decimal("300.00"))
        self.assertEqual(stats["B-3"]["copies_count"], 0)

    def test_05_orm_date_range_and_pagination(self):
        d1 = datetime(2026, 12, 1, 10, 0, 0)
        d2 = datetime(2026, 12, 5, 10, 0, 0)
        d3 = datetime(2026, 12, 10, 10, 0, 0)
        self.service.issue_copy("R-1", "C-1", issued_at=d1)
        self.service.issue_copy("R-2", "C-2", issued_at=d2)
        self.service.issue_copy("R-1", "C-3", issued_at=d3)

        page1, total = self.service.get_loans_paginated(
            date_from=d1.date(), date_to=d3.date(), page=1, page_size=2
        )
        page2, _ = self.service.get_loans_paginated(
            date_from=d1.date(), date_to=d3.date(), page=2, page_size=2
        )
        self.assertEqual(total, 3)
        self.assertEqual(len(page1), 2)
        self.assertEqual(len(page2), 1)

    def test_06_transaction_rollback_on_mid_tx_error(self):
        logs_before = len(self.service.operation_logs)
        with self.assertRaises(RuntimeError):
            self.service.issue_copy("R-1", "C-1", simulate_error_mid_tx=True)

        # Проверяем полный откат: C-1 осталась доступной, выдача и лог не создались
        self.assertTrue(self.service.get_copy("C-1").is_available)
        self.assertEqual(len(self.service.loans), 0)
        self.assertEqual(len(self.service.operation_logs), logs_before)

    def test_07_transaction_rollback_on_domain_error(self):
        self.service.issue_copy("R-1", "C-1")
        with self.assertRaises(BookNotAvailableError):
            self.service.issue_copy("R-2", "C-1")
        self.assertEqual(self.service.get_reader("R-2").active_loan_ids, [])

    def test_08_uniqueness_constraints_enforced(self):
        with self.assertRaises(DuplicateEntityError):
            self.service.add_copy(BookCopy("C-99", "B-1", "INV-001"))  # дубль inventory_number
        with self.assertRaises(DuplicateEntityError):
            self.service.register_reader(Reader("R-99", "Другой", "alex@mail.ru"))  # дубль email

    def test_09_foreign_key_and_delete_protection(self):
        with self.assertRaises(EntityNotFoundError):
            self.service.add_copy(BookCopy("C-99", "NON-EXISTENT-BOOK", "INV-999"))
        with self.assertRaises(EntityInUseError):
            self.service.delete_book("B-1")

    def test_10_idempotent_json_import_no_duplicates(self):
        self.service.issue_copy("R-1", "C-1")
        self.service.export_to_json()

        # Создаём чистую БД и импортируем JSON дважды подряд
        fresh_engine = create_sqlite_engine(":memory:")
        fresh_service = LibraryService(
            repository=LibraryRepository(fresh_engine),
            json_repository=self.json_repo,
        )
        try:
            first_import = fresh_service.import_from_json()
            self.assertEqual(first_import["books"], 3)
            self.assertEqual(first_import["copies"], 3)
            self.assertEqual(first_import["readers"], 2)
            self.assertEqual(first_import["loans"], 1)

            second_import = fresh_service.import_from_json()
            self.assertEqual(second_import, {"books": 0, "copies": 0, "readers": 0, "loans": 0, "logs": 0})
            self.assertEqual(len(fresh_service.books), 3)
            self.assertEqual(len(fresh_service.loans), 1)
        finally:
            fresh_engine.dispose()

    def test_11_duplicate_return_raises_and_keeps_state(self):
        loan = self.service.issue_copy("R-1", "C-1")
        self.service.return_copy(loan.entity_id)
        with self.assertRaises(DuplicateReturnError):
            self.service.return_copy(loan.entity_id)

    def test_12_overdue_accrual_persisted_in_sqlite(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        loan = self.service.issue_copy("R-1", "C-1", issued_at=start)
        overdue = self.service.accrue_overdue_fines(as_of_date=start.date() + timedelta(days=18))
        self.assertEqual(len(overdue), 1)
        self.assertEqual(self.service.get_loan(loan.entity_id).accrued_fine, Decimal("400.00"))


if __name__ == "__main__":
    unittest.main()