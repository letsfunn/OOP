import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from models.books import PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader
from services.services import LibraryService
from exceptions.domain_errors import (
    BookNotAvailableError,
    DuplicateReturnError,
    LoanExtensionError,
    EntityInUseError,
    DuplicateEntityError,
)


class TestLibraryService(unittest.TestCase):
    def setUp(self):
        self.service = LibraryService()
        self.b1 = PrintedBook("B-1", "Мастер и Маргарита", "Булгаков", 1940, 480, "3500.00")
        self.b2 = EBook("B-2", "1984", "Оруэлл", 1949, 320, "2200.00")
        self.b3 = AudioBook("B-3", "Война и мир", "Толстой", 1869, 1225, "4800.00", 30.0)
        self.service.add_book(self.b1)
        self.service.add_book(self.b2)
        self.service.add_book(self.b3)

        self.c1 = BookCopy("C-1", "B-1", "INV-01")
        self.c2 = BookCopy("C-2", "B-2", "INV-02")
        self.service.add_copy(self.c1)
        self.service.add_copy(self.c2)

        self.r1 = Reader("R-1", "Алексей Смирнов", "alex@mail.ru")
        self.r2 = Reader("R-2", "Мария Иванова", "maria@mail.ru")
        self.service.register_reader(self.r1)
        self.service.register_reader(self.r2)

    def test_06_duplicate_id_raises_error(self):
        with self.assertRaises(DuplicateEntityError):
            self.service.add_book(PrintedBook("B-1", "Дубль", "Автор", 2020, 100, "500.00"))

    def test_07_multi_criteria_filter_and_sort(self):
        self.service.issue_copy("R-1", "C-1")  # C-1 занята, B-1 больше недоступна
        filtered = self.service.query_books(book_type="EBook", availability="AVAILABLE")
        self.assertEqual([b.entity_id for b in filtered], ["B-2"])

        sorted_by_price = self.service.query_books(sort_by="price", reverse=True)
        self.assertEqual([b.entity_id for b in sorted_by_price], ["B-3", "B-1", "B-2"])

    def test_08_issue_extend_and_return_cycle(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        loan = self.service.issue_copy("R-1", "C-1", issued_at=start)
        self.assertFalse(self.service.get_copy("C-1").is_available)

        self.service.extend_loan(loan.entity_id, extra_days=5, current_date=start.date())
        self.assertEqual(
            self.service.get_loan(loan.entity_id).due_date,
            start.date() + timedelta(days=19),
        )

        fine = self.service.return_copy(loan.entity_id, returned_at=start + timedelta(days=21))
        self.assertTrue(self.service.get_copy("C-1").is_available)
        self.assertTrue(self.service.get_loan(loan.entity_id).returned)
        self.assertEqual(fine, Decimal("200.00"))

    def test_09_domain_exceptions_and_atomicity(self):
        self.service.issue_copy("R-1", "C-1")
        logs_count = len(self.service.operation_logs)

        with self.assertRaises(BookNotAvailableError):
            self.service.issue_copy("R-2", "C-1")

        self.assertEqual(self.service.get_reader("R-2").active_loan_ids, [])
        self.assertEqual(len(self.service.operation_logs), logs_count)

    def test_10_duplicate_return_and_invalid_extension(self):
        loan = self.service.issue_copy("R-1", "C-1")
        self.service.return_copy(loan.entity_id)

        with self.assertRaises(DuplicateReturnError):
            self.service.return_copy(loan.entity_id)
        with self.assertRaises(LoanExtensionError):
            self.service.extend_loan(loan.entity_id, extra_days=3)

    def test_11_delete_with_dependency_checks(self):
        with self.assertRaises(EntityInUseError):
            self.service.delete_book("B-1")  # есть привязанный экземпляр C-1

        self.service.issue_copy("R-1", "C-1")
        with self.assertRaises(EntityInUseError):
            self.service.delete_copy("C-1")  # экземпляр выдан
        with self.assertRaises(EntityInUseError):
            self.service.delete_reader("R-1")  # у читателя активная выдача

        # Книгу B-3 без копий и выдач можно удалить
        self.service.delete_book("B-3")
        self.assertNotIn("B-3", self.service.books)

    def test_12_overdue_accrual_and_analytics_summary(self):
        start = datetime(2026, 12, 1, 10, 0, 0)
        self.service.issue_copy("R-1", "C-1", issued_at=start)
        check_date = start.date() + timedelta(days=17)  # 3 дня просрочки

        overdue_loans = self.service.accrue_overdue_fines(as_of_date=check_date)
        self.assertEqual(len(overdue_loans), 1)
        self.assertEqual(overdue_loans[0].accrued_fine, Decimal("300.00"))

        stats = self.service.get_analytics_summary(as_of_date=check_date)
        self.assertEqual(stats["overdue_loans_count"], 1)
        self.assertEqual(stats["total_fines"], Decimal("300.00"))
        self.assertEqual(stats["demand_rating"][0]["book_id"], "B-1")