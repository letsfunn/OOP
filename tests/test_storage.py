import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from models.books import PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader
from services.services import LibraryService
from storage.json_repository import JsonRepository


class TestJsonStorageAndBackup(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.json_path = Path(self.temp_dir.name) / "library_data.json"
        self.backup_path = Path(self.temp_dir.name) / "backup.json"
        self.repo = JsonRepository(self.json_path, self.backup_path)
        self.service = LibraryService(json_repository=self.repo)

        self.service.add_book(PrintedBook("B-1", "Мастер и Маргарита", "Булгаков", 1940, 480, "3500.50"))
        self.service.add_book(EBook("B-2", "1984", "Оруэлл", 1949, 320, "2200.00", "EPUB"))
        self.service.add_book(AudioBook("B-3", "Война и мир", "Толстой", 1869, 1225, "4800.00", 30.0))
        self.service.add_copy(BookCopy("C-1", "B-1", "INV-101"))
        self.service.register_reader(Reader("R-1", "Алексей Смирнов", "alex@mail.ru"))

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_13_save_creates_primary_and_backup_json(self):
        self.service.export_to_json()
        self.assertTrue(self.json_path.exists())
        self.assertTrue(self.backup_path.exists())

    def test_14_restore_polymorphic_subclasses(self):
        self.service.export_to_json()
        restored = LibraryService(json_repository=JsonRepository(self.json_path, self.backup_path))
        restored.import_from_json()

        self.assertIsInstance(restored.get_book("B-1"), PrintedBook)
        self.assertIsInstance(restored.get_book("B-2"), EBook)
        self.assertIsInstance(restored.get_book("B-3"), AudioBook)

    def test_15_restore_links_and_availability(self):
        loan = self.service.issue_copy("R-1", "C-1")
        self.service.export_to_json()

        restored = LibraryService(json_repository=JsonRepository(self.json_path, self.backup_path))
        restored.import_from_json()
        self.assertFalse(restored.get_copy("C-1").is_available)
        self.assertIn(loan.entity_id, restored.get_reader("R-1").active_loan_ids)

    def test_16_restore_dates_decimals_and_history(self):
        issued = datetime(2026, 12, 1, 10, 0, 0)
        loan = self.service.issue_copy("R-1", "C-1", issued_at=issued)
        self.service.return_copy(loan.entity_id, returned_at=issued + timedelta(days=16))
        self.service.export_to_json()

        restored = LibraryService(json_repository=JsonRepository(self.json_path, self.backup_path))
        restored.import_from_json()
        self.assertEqual(restored.get_book("B-1").price, Decimal("3500.50"))
        self.assertEqual(restored.get_loan(loan.entity_id).accrued_fine, Decimal("200.00"))
        self.assertEqual(len(restored.operation_logs), 2)


if __name__ == "__main__":
    unittest.main()