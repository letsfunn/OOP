from decimal import Decimal
from models.books import Book, PrintedBook, EBook, AudioBook


class BookFactory:
    """Паттерн «Фабричный метод»: централизованное создание экземпляров подклассов Book."""

    @classmethod
    def create_book(
        cls,
        book_type: str,
        entity_id: str,
        title: str,
        author: str,
        year: int,
        pages: int,
        price: Decimal | float | int | str,
        extra: str | float | None = None,
    ) -> Book:
        normalized = (book_type or "").strip()
        if normalized == "PrintedBook":
            cover = str(extra).strip() if extra is not None and str(extra).strip() else "Твердый"
            return PrintedBook(entity_id, title, author, int(year), int(pages), price, cover)
        if normalized == "EBook":
            fmt = str(extra).strip() if extra is not None and str(extra).strip() else "PDF"
            return EBook(entity_id, title, author, int(year), int(pages), price, fmt)
        if normalized == "AudioBook":
            duration = float(extra) if extra is not None else 8.0
            return AudioBook(entity_id, title, author, int(year), int(pages), price, duration)

        raise ValueError(f"Неизвестный тип книги для фабрики: '{book_type}'.")

    @classmethod
    def create_from_dict(cls, data: dict) -> Book:
        """Создаёт полиморфный объект книги из словаря (БД, JSON или HTTP API)."""
        b_type = data.get("book_type") or data.get("type") or ""
        extra = (
            data.get("extra")
            if data.get("extra") is not None
            else (
                data.get("cover_type")
                or data.get("file_format")
                or data.get("duration_hours")
            )
        )
        return cls.create_book(
            book_type=b_type,
            entity_id=data["entity_id"],
            title=data["title"],
            author=data["author"],
            year=int(data["year"]),
            pages=int(data["pages"]),
            price=data["price"],
            extra=extra,
        )