from datetime import date, datetime
from decimal import Decimal
from models.base import OperationRecord
from models.books import Book
from models.entities import BookCopy, Reader, Loan, Reservation
from models.strategies import FineStrategy, StandardFineStrategy, get_fine_strategy
from storage.db import create_sqlite_engine
from storage.repository import LibraryRepository
from storage.json_repository import JsonRepository


class LibraryService:
    """Сервисный слой: связывает PyQt5 с ORM-репозиторием SQLite, стратегиями и JSON-экспортом."""

    def __init__(
        self,
        repository: LibraryRepository | None = None,
        json_repository: JsonRepository | None = None,
        fine_strategy: FineStrategy | None = None,
    ):
        if repository is None:
            engine = create_sqlite_engine(":memory:")
            repository = LibraryRepository(engine, fine_strategy=fine_strategy)
        elif fine_strategy is not None:
            repository.fine_strategy = fine_strategy
        self.repository = repository
        self.json_repository = json_repository

    # --- Управление паттерном «Стратегия» (FineStrategy) ---

    @property
    def fine_strategy(self) -> FineStrategy:
        return self.repository.fine_strategy

    def set_fine_strategy(self, strategy_key: str) -> FineStrategy:
        """Динамически переключает стратегию расчёта штрафов в сервисе и репозитории."""
        strategy = get_fine_strategy(strategy_key)
        self.repository.fine_strategy = strategy
        return strategy

    # --- Свойства чтения актуального состояния из SQLite ---

    @property
    def books(self) -> dict[str, Book]:
        return self.repository.list_books_dict()

    @property
    def copies(self) -> dict[str, BookCopy]:
        return self.repository.list_copies_dict()

    @property
    def readers(self) -> dict[str, Reader]:
        return self.repository.list_readers_dict()

    @property
    def loans(self) -> dict[str, Loan]:
        return self.repository.list_loans_dict()

    @property
    def reservations(self) -> dict[str, Reservation]:
        return self.repository.list_reservations_dict()

    @property
    def operation_logs(self) -> list[OperationRecord]:
        return self.repository.list_operation_logs()

    # --- CRUD ---

    def add_book(self, book: Book) -> Book:
        return self.repository.add_book(book)

    def update_book(
        self,
        book_id: str,
        title: str | None = None,
        author: str | None = None,
        year: int | None = None,
        pages: int | None = None,
        price: Decimal | float | int | str | None = None,
        extra_attr: str | float | None = None,
    ) -> Book:
        return self.repository.update_book(
            book_id=book_id,
            title=title,
            author=author,
            year=year,
            pages=pages,
            price=price,
            extra_attr=extra_attr,
        )

    def delete_book(self, book_id: str) -> None:
        self.repository.delete_book(book_id)

    def add_copy(self, copy: BookCopy) -> BookCopy:
        return self.repository.add_copy(copy)

    def update_copy(self, copy_id: str, inventory_number: str, condition: str) -> BookCopy:
        return self.repository.update_copy(copy_id, inventory_number, condition)

    def delete_copy(self, copy_id: str) -> None:
        self.repository.delete_copy(copy_id)

    def register_reader(self, reader: Reader) -> Reader:
        return self.repository.add_reader(reader)

    def update_reader(self, reader_id: str, name: str, email: str) -> Reader:
        return self.repository.update_reader(reader_id, name, email)

    def delete_reader(self, reader_id: str) -> None:
        self.repository.delete_reader(reader_id)

    def get_book(self, book_id: str) -> Book:
        return self.repository.get_book(book_id)

    def get_copy(self, copy_id: str) -> BookCopy:
        return self.repository.get_copy(copy_id)

    def get_reader(self, reader_id: str) -> Reader:
        return self.repository.get_reader(reader_id)

    def get_loan(self, loan_id: str) -> Loan:
        return self.repository.get_loan(loan_id)

    def get_reservation(self, reservation_id: str) -> Reservation:
        return self.repository.get_reservation(reservation_id)

    def get_copies_for_book(self, book_id: str) -> list[BookCopy]:
        return self.repository.get_copies_for_book(book_id)

    # --- ORM-запросы (фильтрация, сортировка, JOIN, GROUP BY, пагинация) ---

    def query_books(
        self,
        search_query: str = "",
        book_type: str | None = None,
        availability: str = "ALL",
        sort_by: str = "year",
        reverse: bool = False,
    ) -> list[Book]:
        return self.repository.query_books_orm(
            search_query=search_query,
            book_type=book_type,
            availability=availability,
            sort_by=sort_by,
            reverse=reverse,
        )

    def get_loans_joined(self) -> list[dict]:
        return self.repository.get_loans_joined()

    def get_grouped_book_stats(self) -> list[dict]:
        return self.repository.get_grouped_book_stats()

    def get_loans_paginated(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[Loan], int]:
        return self.repository.get_loans_paginated(
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
        )

    # --- Транзакционные предметные операции ---

    def issue_copy(
        self,
        reader_id: str,
        copy_id: str,
        issued_at: datetime | None = None,
        simulate_error_mid_tx: bool = False,
    ) -> Loan:
        return self.repository.issue_copy_tx(
            reader_id=reader_id,
            copy_id=copy_id,
            issued_at=issued_at,
            simulate_error_mid_tx=simulate_error_mid_tx,
        )

    def return_copy(
        self,
        loan_id: str,
        returned_at: datetime | None = None,
    ) -> Decimal:
        return self.repository.return_copy_tx(
            loan_id=loan_id,
            returned_at=returned_at,
        )

    def extend_loan(
        self,
        loan_id: str,
        extra_days: int,
        current_date: date | None = None,
    ) -> Loan:
        return self.repository.extend_loan_tx(
            loan_id=loan_id,
            extra_days=extra_days,
            current_date=current_date,
        )

    def accrue_overdue_fines(self, as_of_date: date | None = None) -> list[Loan]:
        return self.repository.accrue_overdue_tx(as_of_date=as_of_date)

    # --- Очередь бронирования (экзаменационная функция) ---

    def create_reservation(
        self,
        reader_id: str,
        book_id: str,
        created_at: datetime | None = None,
    ) -> Reservation:
        return self.repository.create_reservation_tx(
            reader_id=reader_id,
            book_id=book_id,
            created_at=created_at,
        )

    def cancel_reservation(self, reservation_id: str) -> Reservation:
        return self.repository.cancel_reservation_tx(reservation_id)

    # --- Аналитика ---

    def get_demand_rating(self) -> list[dict]:
        books_map = self.books
        copies_list = list(self.copies.values())
        loans_list = list(self.loans.values())

        rating: list[dict] = []
        for book in books_map.values():
            b_copies = [c for c in copies_list if c.book_id == book.entity_id]
            b_loans = [ln for ln in loans_list if ln.book_id == book.entity_id]
            rating.append(
                {
                    "book_id": book.entity_id,
                    "title": book.title,
                    "author": book.author,
                    "type": book.__class__.__name__,
                    "total_copies": len(b_copies),
                    "available_copies": sum(1 for c in b_copies if c.is_available),
                    "total_loans": len(b_loans),
                    "active_loans": sum(1 for ln in b_loans if not ln.returned),
                }
            )
        rating.sort(key=lambda item: (item["total_loans"], item["active_loans"]), reverse=True)
        return rating

    def get_analytics_summary(self, as_of_date: date | None = None) -> dict:
        check_date = as_of_date or date.today()
        books_map = self.books
        copies_map = self.copies
        readers_map = self.readers
        loans_map = self.loans

        active_loans = [ln for ln in loans_map.values() if not ln.returned]
        overdue_items: list[dict] = []

        for ln in active_loans:
            if check_date > ln.due_date:
                days = (check_date - ln.due_date).days
                book = books_map[ln.book_id]
                reader = readers_map[ln.reader_id]
                est_fine = max(ln.accrued_fine, self.fine_strategy.calculate_fine(book, days))
                overdue_items.append(
                    {
                        "loan_id": ln.entity_id,
                        "reader_name": reader.name,
                        "book_title": book.title,
                        "copy_id": ln.copy_id,
                        "due_date": ln.due_date.isoformat(),
                        "overdue_days": days,
                        "fine": est_fine,
                    }
                )

        return {
            "total_books": len(books_map),
            "total_copies": len(copies_map),
            "available_copies": sum(1 for c in copies_map.values() if c.is_available),
            "total_readers": len(readers_map),
            "active_loans_count": len(active_loans),
            "overdue_loans_count": len(overdue_items),
            "total_fines": sum((ln.accrued_fine for ln in loans_map.values()), Decimal("0.00")),
            "total_fund_value": sum((b.price for b in books_map.values()), Decimal("0.00")),
            "overdue_items": overdue_items,
            "demand_rating": self.get_demand_rating(),
        }

    # --- Применение данных внешнего API и фонового аудита (ПР №10) ---

    def apply_external_catalog(self, validated_payload: dict) -> dict[str, int]:
        """Транзакционно сохраняет проверенные данные внешнего каталога в SQLite."""
        return self.repository.sync_external_catalog_tx(
            source_name=validated_payload["source"],
            items=validated_payload["items"],
        )

    def finalize_local_audit(self, audit_report: dict) -> None:
        """Фиксирует результат фонового аудита фонда в журнале операций SQLite."""
        details = (
            f"Фоновый аудит фонда: проверено книг={audit_report['books_checked']}, "
            f"экземпляров={audit_report['copies_checked']}, "
            f"обновлено просрочек={audit_report['overdue_updated']}, "
            f"общий штраф={audit_report['total_fines']} тенге"
        )
        self.repository.log_custom_operation_tx(
            action_type="BACKGROUND_AUDIT",
            affected_entities=["catalog:all", "loans:overdue"],
            details=details,
        )

    # --- Совместимость с GUI: экспорт и идемпотентный импорт JSON ---

    def save_state(self) -> None:
        """Состояние автоматически фиксируется транзакциями SQLite."""
        pass

    def load_state(self) -> None:
        """Данные читаются напрямую из SQLite при обращении к репозиторию."""
        pass

    def export_to_json(self, target_repo: JsonRepository | None = None) -> None:
        repo = target_repo or self.json_repository
        if repo is None:
            raise RuntimeError("JSON-репозиторий для экспорта не настроен.")
        repo.save(
            books=self.books,
            copies=self.copies,
            readers=self.readers,
            loans=self.loans,
            operation_logs=self.operation_logs,
        )

    def import_from_json(self, source_repo: JsonRepository | None = None) -> dict[str, int]:
        repo = source_repo or self.json_repository
        if repo is None:
            raise RuntimeError("JSON-репозиторий для импорта не настроен.")
        books, copies, readers, loans, logs = repo.load()
        return self.repository.import_from_json_tx(books, copies, readers, loans, logs)