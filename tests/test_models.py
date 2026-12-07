import unittest
from decimal import Decimal
from models.base import BaseEntity
from models.books import PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader


class TestModelsAndPolymorphism(unittest.TestCase):
    def test_01_abc_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            BaseEntity("ID-0")  # type: ignore[abstract]

    def test_02_polymorphic_loan_periods(self):
        b1 = PrintedBook("B-1", "Мастер и Маргарита", "Булгаков", 1940, 480, "3500.00")
        b2 = EBook("B-2", "1984", "Оруэлл", 1949, 320, "2200.00")
        b3 = AudioBook("B-3", "Война и мир", "Толстой", 1869, 1225, "4800.00", 30.0)
        self.assertEqual([b.get_loan_period() for b in (b1, b2, b3)], [14, 21, 10])

    def test_03_fine_calculation_decimal(self):
        book = PrintedBook("B-1", "Книга", "Автор", 2000, 200, "1000.00")
        self.assertEqual(book.calculate_fine(0), Decimal("0.00"))
        self.assertEqual(book.calculate_fine(3), Decimal("300.00"))

    def test_04_property_validation_rejects_invalid_and_bool(self):
        book = PrintedBook("B-1", "Книга", "Автор", 2000, 200, "1000.00")
        with self.assertRaises(ValueError):
            book.pages = 0
        with self.assertRaises(ValueError):
            book.pages = True  # type: ignore[assignment]
        with self.assertRaises(ValueError):
            book.price = -10

    def test_05_entities_creation_and_summary(self):
        copy = BookCopy("C-1", "B-1", "INV-01")
        reader = Reader("R-1", "Иван Петров", "ivan@mail.ru")
        self.assertIn("Доступен", copy.get_summary())
        self.assertIn("Иван Петров", reader.get_summary())