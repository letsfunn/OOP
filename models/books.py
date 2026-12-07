from decimal import Decimal, InvalidOperation
from models.base import BaseEntity, HistoryMixin


class Book(HistoryMixin, BaseEntity):
    """Базовая модель издания (наследует BaseEntity и HistoryMixin)."""

    total_books_created: int = 0

    def __init__(
        self,
        entity_id: str,
        title: str,
        author: str,
        year: int,
        pages: int,
        price: Decimal | float | int | str,
    ):
        super().__init__(entity_id)
        if not title or not title.strip():
            raise ValueError("Название книги не может быть пустым.")
        if not author or not author.strip():
            raise ValueError("Автор книги не может быть пустым.")
        if isinstance(year, bool) or not isinstance(year, int) or year <= 0:
            raise ValueError(f"Некорректный год издания: {year}")

        self.title = title.strip()
        self.author = author.strip()
        self.year = year

        self._pages: int = 0
        self._price: Decimal = Decimal("0.00")

        self.pages = pages
        self.price = price

        Book.total_books_created += 1

    @property
    def pages(self) -> int:
        return self._pages

    @pages.setter
    def pages(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(
                f"Количество страниц должно быть положительным целым числом! Передано: {value}"
            )
        self._pages = value

    @property
    def price(self) -> Decimal:
        return self._price

    @price.setter
    def price(self, value: Decimal | float | int | str) -> None:
        if isinstance(value, bool):
            raise ValueError("Цена не может быть логическим значением.")
        try:
            dec_value = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(f"Некорректное значение цены: {value}") from exc

        if dec_value < Decimal("0"):
            raise ValueError(f"Цена не может быть отрицательной! Передано: {value}")
        self._price = dec_value.quantize(Decimal("0.01"))

    def get_loan_period(self) -> int:
        """Базовый срок выдачи в днях."""
        return 14

    def calculate_fine(self, overdue_days: int) -> Decimal:
        """Расчёт штрафа за просрочку: 100.00 тенге/день."""
        if overdue_days <= 0:
            return Decimal("0.00")
        return (Decimal(overdue_days) * Decimal("100.00")).quantize(Decimal("0.01"))

    def get_summary(self) -> str:
        return (
            f"[{self.entity_id}] «{self.title}» — {self.author} ({self.year} г.) | "
            f"{self.pages} стр. | {self.price} тенге"
        )

    def to_dict(self) -> dict:
        return {
            "type": self.__class__.__name__,
            "entity_id": self.entity_id,
            "title": self.title,
            "author": self.author,
            "year": self.year,
            "pages": self.pages,
            "price": str(self.price),
            "history": self.get_history(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Book":
        book_type = data.get("type", "Book")
        subclasses: dict[str, type[Book]] = {
            "Book": Book,
            "PrintedBook": PrintedBook,
            "EBook": EBook,
            "AudioBook": AudioBook,
        }
        target_cls = subclasses.get(book_type)
        if target_cls is None:
            raise ValueError(f"Неизвестный тип книги в JSON: {book_type}")
        return target_cls._create_from_dict(data)

    @classmethod
    def _create_from_dict(cls, data: dict) -> "Book":
        obj = cls(
            entity_id=data["entity_id"],
            title=data["title"],
            author=data["author"],
            year=int(data["year"]),
            pages=int(data["pages"]),
            price=Decimal(data["price"]),
        )
        obj.history = list(data.get("history", []))
        return obj

    def __str__(self) -> str:
        return self.get_summary()

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(entity_id={self.entity_id!r}, "
            f"title={self.title!r}, author={self.author!r}, year={self.year!r})"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Book):
            return NotImplemented
        return self.entity_id == other.entity_id

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Book):
            return NotImplemented
        return self.year < other.year


class PrintedBook(Book):
    """Подкласс 1: Печатная книга (срок выдачи — 14 дней)."""

    def __init__(
        self,
        entity_id: str,
        title: str,
        author: str,
        year: int,
        pages: int,
        price: Decimal | float | int | str,
        cover_type: str = "Твердый",
    ):
        super().__init__(entity_id, title, author, year, pages, price)
        self.cover_type = cover_type

    def get_loan_period(self) -> int:
        return 14

    def get_summary(self) -> str:
        return f"[Печатная] {super().get_summary()} | Обложка: {self.cover_type}"

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["cover_type"] = self.cover_type
        return data

    @classmethod
    def _create_from_dict(cls, data: dict) -> "PrintedBook":
        obj = cls(
            entity_id=data["entity_id"],
            title=data["title"],
            author=data["author"],
            year=int(data["year"]),
            pages=int(data["pages"]),
            price=Decimal(data["price"]),
            cover_type=data.get("cover_type", "Твердый"),
        )
        obj.history = list(data.get("history", []))
        return obj


class EBook(Book):
    """Подкласс 2: Электронная книга (срок выдачи — 21 день)."""

    def __init__(
        self,
        entity_id: str,
        title: str,
        author: str,
        year: int,
        pages: int,
        price: Decimal | float | int | str,
        file_format: str = "PDF",
    ):
        super().__init__(entity_id, title, author, year, pages, price)
        self.file_format = file_format

    def get_loan_period(self) -> int:
        return 21

    def get_summary(self) -> str:
        return f"[Электронная] {super().get_summary()} | Формат: {self.file_format}"

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["file_format"] = self.file_format
        return data

    @classmethod
    def _create_from_dict(cls, data: dict) -> "EBook":
        obj = cls(
            entity_id=data["entity_id"],
            title=data["title"],
            author=data["author"],
            year=int(data["year"]),
            pages=int(data["pages"]),
            price=Decimal(data["price"]),
            file_format=data.get("file_format", "PDF"),
        )
        obj.history = list(data.get("history", []))
        return obj


class AudioBook(Book):
    """Подкласс 3: Аудиокнига (срок выдачи — 10 дней)."""

    def __init__(
        self,
        entity_id: str,
        title: str,
        author: str,
        year: int,
        pages: int,
        price: Decimal | float | int | str,
        duration_hours: float = 8.0,
    ):
        super().__init__(entity_id, title, author, year, pages, price)
        if duration_hours <= 0:
            raise ValueError("Длительность аудиокниги должна быть положительной.")
        self.duration_hours = float(duration_hours)

    def get_loan_period(self) -> int:
        return 10

    def get_summary(self) -> str:
        return f"[Аудиокнига] {super().get_summary()} | Длительность: {self.duration_hours} ч."

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["duration_hours"] = self.duration_hours
        return data

    @classmethod
    def _create_from_dict(cls, data: dict) -> "AudioBook":
        obj = cls(
            entity_id=data["entity_id"],
            title=data["title"],
            author=data["author"],
            year=int(data["year"]),
            pages=int(data["pages"]),
            price=Decimal(data["price"]),
            duration_hours=float(data.get("duration_hours", 8.0)),
        )
        obj.history = list(data.get("history", []))
        return obj