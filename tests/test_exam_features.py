import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from models.books import PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader
from models.factory import BookFactory
from models.strategies import (
    StandardFineStrategy,
    StudentDiscountFineStrategy,
    StrictFineStrategy,
)
from storage.db import create_sqlite_engine
from storage.repository import LibraryRepository
from services.services import LibraryService
from exceptions.domain_errors import (
    BookNotAvailableError,
    EntityInUseError,
    ReservationError,
)


class TestExamPortfolioFeatures(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "exam_library.db"
        self.engine = create_sqlite_engine(self.db_path)
        self.service = LibraryService(repository=LibraryRepository(self.engine))

        self.b1 = BookFactory.create_book(
            "PrintedBook", "B-1", "Мастер и Маргарита", "Булгаков", 1940, 480, "3500.00", "Твердый"
        )
        self.b2 = BookFactory.create_book(
            "EBook", "B-2", "1984", "Оруэлл", 1949, 320, "2200.00", "EPUB"
        )
        self.service.add_book(self.b1)
        self.service.add_book(self.b2)

        self.service.add_copy(BookCopy("C-1", "B-1", "INV-001"))
        self.service.add_copy(BookCopy("C-2", "B-2", "INV-002"))

        self.service.register_reader(Reader("R-1", "Алексей Смирнов", "alex@mail.ru"))
        self.service.register_reader(Reader("R-2", "Мария Иванова", "maria@mail.ru"))
        self.service.register_reader(Reader("R-3", "Иван Петров", "ivan@mail.ru"))

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_01_factory_creates_all_polymorphic_subclasses(self):
        p = BookFactory.create_book("PrintedBook", "F-1", "Книга 1", "Автор", 2020, 200, "1000", "Мягкий")
        e = BookFactory.create_book("EBook", "F-2", "Книга 2", "Автор", 2021, 150, "800", "FB2")
        a = BookFactory.create_book("AudioBook", "F-3", "Книга 3", "Автор", 2022, 300, "1200", 11.5)

        self.assertIsInstance(p, PrintedBook)
        self.assertEqual(p.cover_type, "Мягкий")
        self.assertIsInstance(e, EBook)
        self.assertEqual(e.file_format, "FB2")
        self.assertIsInstance(a, AudioBook)
        self.assertEqual(a.duration_hours, 11.5)

    def test_02_factory_rejects_unknown_type(self):
        with self.assertRaises(ValueError):
            BookFactory.create_book("ComicBook", "F-99", "Неизвестный", "Автор", 2020, 50, "500")

    def test_03_fine_strategies_calculation(self):
        # PrintedBook: базовая ставка 100.00/день, 4 дня просрочки -> 400.00
        self.assertEqual(StandardFineStrategy().calculate_fine(self.b1, 4), Decimal("400.00"))
        self.assertEqual(StudentDiscountFineStrategy().calculate_fine(self.b1, 4), Decimal("200.00"))
        self.assertEqual(StrictFineStrategy().calculate_fine(self.b1, 4), Decimal("800.00"))

    def test_04_service_switches_fine_strategy_at_runtime(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        loan = self.service.issue_copy("R-1", "C-1", issued_at=start)

        # Переключаем стратегию на льготную студенческую (50%)
        self.service.set_fine_strategy("student")
        fine = self.service.return_copy(loan.entity_id, returned_at=start + timedelta(days=18))  # 4 дня просрочки
        self.assertEqual(fine, Decimal("200.00"))

    def test_05_reservation_rejected_when_free_copy_exists(self):
        with self.assertRaises(ReservationError):
            self.service.create_reservation("R-1", "B-1")

    def test_06_reservation_created_when_all_copies_busy(self):
        self.service.issue_copy("R-1", "C-1")
        res = self.service.create_reservation("R-2", "B-1")
        self.assertEqual(res.status, "ACTIVE")
        self.assertIsNone(res.assigned_copy_id)

    def test_07_duplicate_active_reservation_rejected(self):
        self.service.issue_copy("R-1", "C-1")
        self.service.create_reservation("R-2", "B-1")
        with self.assertRaises(ReservationError):
            self.service.create_reservation("R-2", "B-1")

    def test_08_return_auto_assigns_copy_to_first_in_queue(self):
        loan = self.service.issue_copy("R-1", "C-1")
        res_first = self.service.create_reservation("R-2", "B-1")
        res_second = self.service.create_reservation("R-3", "B-1")

        self.service.return_copy(loan.entity_id)

        updated_first = self.service.get_reservation(res_first.entity_id)
        updated_second = self.service.get_reservation(res_second.entity_id)
        self.assertEqual(updated_first.assigned_copy_id, "C-1")
        self.assertIsNone(updated_second.assigned_copy_id)

    def test_09_reserved_copy_blocked_for_other_readers(self):
        loan = self.service.issue_copy("R-1", "C-1")
        self.service.create_reservation("R-2", "B-1")
        self.service.return_copy(loan.entity_id)

        # R-3 не может забрать C-1, пока она закреплена по брони за R-2
        with self.assertRaises(BookNotAvailableError):
            self.service.issue_copy("R-3", "C-1")

    def test_10_reserving_reader_issues_copy_and_fulfills_reservation(self):
        loan1 = self.service.issue_copy("R-1", "C-1")
        res = self.service.create_reservation("R-2", "B-1")
        self.service.return_copy(loan1.entity_id)

        loan2 = self.service.issue_copy("R-2", "C-1")
        self.assertEqual(loan2.reader_id, "R-2")
        self.assertEqual(self.service.get_reservation(res.entity_id).status, "FULFILLED")

    def test_11_cancel_reservation_reassigns_copy_to_next_reader(self):
        loan = self.service.issue_copy("R-1", "C-1")
        res1 = self.service.create_reservation("R-2", "B-1")
        res2 = self.service.create_reservation("R-3", "B-1")
        self.service.return_copy(loan.entity_id)

        # Отменяем бронь R-2 — закреплённый экземпляр C-1 должен перейти к R-3
        self.service.cancel_reservation(res1.entity_id)
        self.assertEqual(self.service.get_reservation(res1.entity_id).status, "CANCELLED")
        self.assertEqual(self.service.get_reservation(res2.entity_id).assigned_copy_id, "C-1")

    def test_12_delete_reader_with_active_reservation_raises(self):
        self.service.issue_copy("R-1", "C-1")
        self.service.create_reservation("R-2", "B-1")
        with self.assertRaises(EntityInUseError):
            self.service.delete_reader("R-2")


if __name__ == "__main__":
    unittest.main()