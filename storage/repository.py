import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from sqlalchemy import select, func, and_
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker, selectinload

from models.base import OperationRecord
from models.books import Book
from models.entities import BookCopy, Reader, Loan, Reservation
from models.factory import BookFactory
from models.strategies import FineStrategy, StandardFineStrategy
from storage.db import create_session_factory, init_db
from storage.orm_models import (
    BookORM,
    BookCopyORM,
    ReaderORM,
    LoanORM,
    OperationLogORM,
    ReservationORM,
)
from exceptions.domain_errors import (
    BookNotAvailableError,
    DuplicateReturnError,
    LoanExtensionError,
    EntityNotFoundError,
    DuplicateEntityError,
    EntityInUseError,
    ReservationError,
)


class LibraryRepository:
    """Репозиторий SQLAlchemy 2.x для работы с SQLite: CRUD, запросы, транзакции и очередь броней."""

    MAX_EXTENSIONS = 2

    def __init__(self, engine: Engine, fine_strategy: FineStrategy | None = None):
        self.engine = engine
        self.fine_strategy: FineStrategy = fine_strategy or StandardFineStrategy()
        init_db(self.engine)
        self.session_factory: sessionmaker[Session] = create_session_factory(self.engine)

    # --- Маппинг ORM <-> Доменные модели ---

    @staticmethod
    def _book_to_domain(row: BookORM) -> Book:
        obj = BookFactory.create_from_dict(
            {
                "entity_id": row.entity_id,
                "book_type": row.book_type,
                "title": row.title,
                "author": row.author,
                "year": row.year,
                "pages": row.pages,
                "price": Decimal(str(row.price)).quantize(Decimal("0.01")),
                "cover_type": row.cover_type,
                "file_format": row.file_format,
                "duration_hours": row.duration_hours,
            }
        )
        obj.history = json.loads(row.history_json or "[]")
        return obj

    @staticmethod
    def _copy_to_domain(row: BookCopyORM) -> BookCopy:
        obj = BookCopy(
            entity_id=row.entity_id,
            book_id=row.book_id,
            inventory_number=row.inventory_number,
            is_available=row.is_available,
            condition=row.condition,
        )
        obj.history = json.loads(row.history_json or "[]")
        return obj

    @staticmethod
    def _reader_to_domain(row: ReaderORM) -> Reader:
        active_ids = [ln.entity_id for ln in row.loans if not ln.returned]
        obj = Reader(
            entity_id=row.entity_id,
            name=row.name,
            email=row.email,
            active_loan_ids=active_ids,
        )
        obj.history = json.loads(row.history_json or "[]")
        return obj

    @staticmethod
    def _loan_to_domain(row: LoanORM) -> Loan:
        obj = Loan(
            entity_id=row.entity_id,
            reader_id=row.reader_id,
            copy_id=row.copy_id,
            book_id=row.book_id,
            issued_at=row.issued_at,
            due_date=row.due_date,
            returned_at=row.returned_at,
            extensions_count=row.extensions_count,
            accrued_fine=Decimal(str(row.accrued_fine)).quantize(Decimal("0.01")),
            returned=row.returned,
        )
        obj.history = json.loads(row.history_json or "[]")
        return obj

    @staticmethod
    def _reservation_to_domain(row: ReservationORM) -> Reservation:
        obj = Reservation(
            entity_id=row.entity_id,
            book_id=row.book_id,
            reader_id=row.reader_id,
            created_at=row.created_at,
            status=row.status,
            assigned_copy_id=row.assigned_copy_id,
        )
        obj.history = json.loads(row.history_json or "[]")
        return obj

    @staticmethod
    def _log_to_domain(row: OperationLogORM) -> OperationRecord:
        return OperationRecord(
            operation_id=row.operation_id,
            timestamp=row.timestamp,
            action_type=row.action_type,
            affected_entities=json.loads(row.affected_entities_json or "[]"),
            details=row.details,
        )

    @staticmethod
    def _append_history_json(raw_json: str, event: str) -> str:
        items = json.loads(raw_json or "[]")
        items.append(event)
        return json.dumps(items, ensure_ascii=False)

    # --- CRUD операции ---

    def add_book(self, book: Book) -> Book:
        try:
            with self.session_factory() as session:
                with session.begin():
                    if session.get(BookORM, book.entity_id) is not None:
                        raise DuplicateEntityError(f"Книга с ID '{book.entity_id}' уже существует.")
                    row = BookORM(
                        entity_id=book.entity_id,
                        book_type=book.__class__.__name__,
                        title=book.title,
                        author=book.author,
                        year=book.year,
                        pages=book.pages,
                        price=book.price,
                        cover_type=getattr(book, "cover_type", None),
                        file_format=getattr(book, "file_format", None),
                        duration_hours=getattr(book, "duration_hours", None),
                        history_json=json.dumps(book.get_history(), ensure_ascii=False),
                    )
                    session.add(row)
                return self.get_book(book.entity_id)
        except IntegrityError as exc:
            raise DuplicateEntityError(
                f"Нарушение уникальности книги '{book.entity_id}': {exc.orig}"
            ) from exc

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
        with self.session_factory() as session:
            with session.begin():
                row = session.get(BookORM, book_id)
                if row is None:
                    raise EntityNotFoundError(f"Книга '{book_id}' не найдена.")

                domain_book = self._book_to_domain(row)
                if title is not None:
                    if not title.strip():
                        raise ValueError("Название книги не может быть пустым.")
                    domain_book.title = title.strip()
                if author is not None:
                    if not author.strip():
                        raise ValueError("Автор книги не может быть пустым.")
                    domain_book.author = author.strip()
                if year is not None:
                    if isinstance(year, bool) or not isinstance(year, int) or year <= 0:
                        raise ValueError("Год издания должен быть положительным целым числом.")
                    domain_book.year = year
                if pages is not None:
                    domain_book.pages = pages
                if price is not None:
                    domain_book.price = price

                row.title = domain_book.title
                row.author = domain_book.author
                row.year = domain_book.year
                row.pages = domain_book.pages
                row.price = domain_book.price

                if extra_attr is not None:
                    if row.book_type == "PrintedBook":
                        row.cover_type = str(extra_attr).strip() or "Твердый"
                    elif row.book_type == "EBook":
                        row.file_format = str(extra_attr).strip() or "PDF"
                    elif row.book_type == "AudioBook":
                        dur = float(extra_attr)
                        if dur <= 0:
                            raise ValueError("Длительность аудиокниги должна быть > 0.")
                        row.duration_hours = dur

            return self.get_book(book_id)

    def delete_book(self, book_id: str) -> None:
        try:
            with self.session_factory() as session:
                with session.begin():
                    row = session.get(BookORM, book_id)
                    if row is None:
                        raise EntityNotFoundError(f"Книга '{book_id}' не найдена.")
                    copies_count = session.scalar(
                        select(func.count(BookCopyORM.entity_id)).where(BookCopyORM.book_id == book_id)
                    ) or 0
                    if copies_count > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить книгу '{book_id}': к ней привязано экземпляров ({copies_count})."
                        )
                    loans_count = session.scalar(
                        select(func.count(LoanORM.entity_id)).where(LoanORM.book_id == book_id)
                    ) or 0
                    if loans_count > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить книгу '{book_id}': она фигурирует в журнале выдач ({loans_count})."
                        )
                    active_res = session.scalar(
                        select(func.count(ReservationORM.entity_id)).where(
                            and_(
                                ReservationORM.book_id == book_id,
                                ReservationORM.status == "ACTIVE",
                            )
                        )
                    ) or 0
                    if active_res > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить книгу '{book_id}': на неё оформлены активные брони ({active_res})."
                        )
                    session.delete(row)
        except IntegrityError as exc:
            raise EntityInUseError(
                f"Нельзя удалить книгу '{book_id}': есть связанные записи в БД."
            ) from exc

    def add_copy(self, copy: BookCopy) -> BookCopy:
        try:
            with self.session_factory() as session:
                with session.begin():
                    if session.get(BookCopyORM, copy.entity_id) is not None:
                        raise DuplicateEntityError(f"Экземпляр с ID '{copy.entity_id}' уже существует.")
                    if session.get(BookORM, copy.book_id) is None:
                        raise EntityNotFoundError(f"Книга с ID '{copy.book_id}' не найдена.")
                    row = BookCopyORM(
                        entity_id=copy.entity_id,
                        book_id=copy.book_id,
                        inventory_number=copy.inventory_number,
                        is_available=copy.is_available,
                        condition=copy.condition,
                        history_json=json.dumps(copy.get_history(), ensure_ascii=False),
                    )
                    session.add(row)
            return self.get_copy(copy.entity_id)
        except IntegrityError as exc:
            raise DuplicateEntityError(
                f"Нарушение уникальности или внешнего ключа для экземпляра '{copy.entity_id}': {exc.orig}"
            ) from exc

    def update_copy(self, copy_id: str, inventory_number: str, condition: str) -> BookCopy:
        if not inventory_number.strip():
            raise ValueError("Инвентарный номер не может быть пустым.")
        try:
            with self.session_factory() as session:
                with session.begin():
                    row = session.get(BookCopyORM, copy_id)
                    if row is None:
                        raise EntityNotFoundError(f"Экземпляр '{copy_id}' не найден.")
                    row.inventory_number = inventory_number.strip()
                    row.condition = condition.strip() or "Хорошее"
            return self.get_copy(copy_id)
        except IntegrityError as exc:
            raise DuplicateEntityError(
                f"Инвентарный номер '{inventory_number}' уже занят другим экземпляром."
            ) from exc

    def delete_copy(self, copy_id: str) -> None:
        try:
            with self.session_factory() as session:
                with session.begin():
                    row = session.get(BookCopyORM, copy_id)
                    if row is None:
                        raise EntityNotFoundError(f"Экземпляр '{copy_id}' не найден.")
                    if not row.is_available:
                        raise EntityInUseError(
                            f"Нельзя удалить экземпляр '{copy_id}': он сейчас выдан читателю."
                        )
                    loans_count = session.scalar(
                        select(func.count(LoanORM.entity_id)).where(LoanORM.copy_id == copy_id)
                    ) or 0
                    if loans_count > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить экземпляр '{copy_id}': по нему есть история выдач ({loans_count})."
                        )
                    active_res = session.scalar(
                        select(func.count(ReservationORM.entity_id)).where(
                            and_(
                                ReservationORM.assigned_copy_id == copy_id,
                                ReservationORM.status == "ACTIVE",
                            )
                        )
                    ) or 0
                    if active_res > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить экземпляр '{copy_id}': он зарезервирован по активной брони."
                        )
                    session.delete(row)
        except IntegrityError as exc:
            raise EntityInUseError(
                f"Нельзя удалить экземпляр '{copy_id}': есть связанные выдачи."
            ) from exc

    def add_reader(self, reader: Reader) -> Reader:
        try:
            with self.session_factory() as session:
                with session.begin():
                    if session.get(ReaderORM, reader.entity_id) is not None:
                        raise DuplicateEntityError(
                            f"Читатель с ID '{reader.entity_id}' уже зарегистрирован."
                        )
                    row = ReaderORM(
                        entity_id=reader.entity_id,
                        name=reader.name,
                        email=reader.email,
                        history_json=json.dumps(reader.get_history(), ensure_ascii=False),
                    )
                    session.add(row)
            return self.get_reader(reader.entity_id)
        except IntegrityError as exc:
            raise DuplicateEntityError(
                f"Читатель с ID '{reader.entity_id}' или email '{reader.email}' уже существует."
            ) from exc

    def update_reader(self, reader_id: str, name: str, email: str) -> Reader:
        if not name or not name.strip():
            raise ValueError("Имя читателя не может быть пустым.")
        if "@" not in email:
            raise ValueError(f"Некорректный email: {email}")
        try:
            with self.session_factory() as session:
                with session.begin():
                    row = session.get(ReaderORM, reader_id)
                    if row is None:
                        raise EntityNotFoundError(f"Читатель '{reader_id}' не найден.")
                    row.name = name.strip()
                    row.email = email.strip()
            return self.get_reader(reader_id)
        except IntegrityError as exc:
            raise DuplicateEntityError(f"Email '{email}' уже используется другим читателем.") from exc

    def delete_reader(self, reader_id: str) -> None:
        try:
            with self.session_factory() as session:
                with session.begin():
                    row = session.get(ReaderORM, reader_id)
                    if row is None:
                        raise EntityNotFoundError(f"Читатель '{reader_id}' не найден.")
                    loans_count = session.scalar(
                        select(func.count(LoanORM.entity_id)).where(LoanORM.reader_id == reader_id)
                    ) or 0
                    if loans_count > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить читателя '{reader_id}': за ним закреплены выдачи ({loans_count})."
                        )
                    active_res = session.scalar(
                        select(func.count(ReservationORM.entity_id)).where(
                            and_(
                                ReservationORM.reader_id == reader_id,
                                ReservationORM.status == "ACTIVE",
                            )
                        )
                    ) or 0
                    if active_res > 0:
                        raise EntityInUseError(
                            f"Нельзя удалить читателя '{reader_id}': у него есть активные брони ({active_res})."
                        )
                    session.delete(row)
        except IntegrityError as exc:
            raise EntityInUseError(
                f"Нельзя удалить читателя '{reader_id}': есть связанные выдачи."
            ) from exc

    # --- Получение одиночных и списковых записей ---

    def get_book(self, book_id: str) -> Book:
        with self.session_factory() as session:
            row = session.get(BookORM, book_id)
            if row is None:
                raise EntityNotFoundError(f"Книга '{book_id}' не найдена.")
            return self._book_to_domain(row)

    def get_copy(self, copy_id: str) -> BookCopy:
        with self.session_factory() as session:
            row = session.get(BookCopyORM, copy_id)
            if row is None:
                raise EntityNotFoundError(f"Экземпляр '{copy_id}' не найден.")
            return self._copy_to_domain(row)

    def get_reader(self, reader_id: str) -> Reader:
        with self.session_factory() as session:
            stmt = (
                select(ReaderORM)
                .options(selectinload(ReaderORM.loans))
                .where(ReaderORM.entity_id == reader_id)
            )
            row = session.scalar(stmt)
            if row is None:
                raise EntityNotFoundError(f"Читатель '{reader_id}' не найден.")
            return self._reader_to_domain(row)

    def get_loan(self, loan_id: str) -> Loan:
        with self.session_factory() as session:
            row = session.get(LoanORM, loan_id)
            if row is None:
                raise EntityNotFoundError(f"Выдача '{loan_id}' не найдена.")
            return self._loan_to_domain(row)

    def get_reservation(self, reservation_id: str) -> Reservation:
        with self.session_factory() as session:
            row = session.get(ReservationORM, reservation_id)
            if row is None:
                raise EntityNotFoundError(f"Бронирование '{reservation_id}' не найдено.")
            return self._reservation_to_domain(row)

    def list_books_dict(self) -> dict[str, Book]:
        with self.session_factory() as session:
            rows = session.scalars(select(BookORM)).all()
            return {r.entity_id: self._book_to_domain(r) for r in rows}

    def list_copies_dict(self) -> dict[str, BookCopy]:
        with self.session_factory() as session:
            rows = session.scalars(select(BookCopyORM)).all()
            return {r.entity_id: self._copy_to_domain(r) for r in rows}

    def list_readers_dict(self) -> dict[str, Reader]:
        with self.session_factory() as session:
            rows = session.scalars(
                select(ReaderORM).options(selectinload(ReaderORM.loans))
            ).all()
            return {r.entity_id: self._reader_to_domain(r) for r in rows}

    def list_loans_dict(self) -> dict[str, Loan]:
        with self.session_factory() as session:
            rows = session.scalars(select(LoanORM)).all()
            return {r.entity_id: self._loan_to_domain(r) for r in rows}

    def list_reservations_dict(self) -> dict[str, Reservation]:
        with self.session_factory() as session:
            rows = session.scalars(
                select(ReservationORM).order_by(
                    ReservationORM.created_at.asc(), ReservationORM.entity_id.asc()
                )
            ).all()
            return {r.entity_id: self._reservation_to_domain(r) for r in rows}

    def list_operation_logs(self) -> list[OperationRecord]:
        with self.session_factory() as session:
            rows = session.scalars(
                select(OperationLogORM).order_by(OperationLogORM.operation_id.asc())
            ).all()
            return [self._log_to_domain(r) for r in rows]

    def get_copies_for_book(self, book_id: str) -> list[BookCopy]:
        self.get_book(book_id)
        with self.session_factory() as session:
            rows = session.scalars(
                select(BookCopyORM).where(BookCopyORM.book_id == book_id)
            ).all()
            return [self._copy_to_domain(r) for r in rows]

    # --- 5 обязательных ORM-запросов ПР №9 ---

    def query_books_orm(
        self,
        search_query: str = "",
        book_type: str | None = None,
        availability: str = "ALL",
        sort_by: str = "year",
        reverse: bool = False,
    ) -> list[Book]:
        """Запрос 1 и 2: Фильтрация и сортировка книг на уровне SQLAlchemy."""
        sort_columns = {
            "year": BookORM.year,
            "price": BookORM.price,
            "title": BookORM.title,
        }
        if sort_by not in sort_columns:
            raise ValueError(f"Неизвестное поле сортировки: {sort_by}")

        with self.session_factory() as session:
            stmt = select(BookORM)

            if book_type and book_type != "ALL":
                stmt = stmt.where(BookORM.book_type == book_type)

            if availability == "AVAILABLE":
                avail_subq = select(BookCopyORM.book_id).where(BookCopyORM.is_available.is_(True))
                stmt = stmt.where(BookORM.entity_id.in_(avail_subq))
            elif availability == "UNAVAILABLE":
                avail_subq = select(BookCopyORM.book_id).where(BookCopyORM.is_available.is_(True))
                stmt = stmt.where(BookORM.entity_id.notin_(avail_subq))

            order_col = sort_columns[sort_by]
            stmt = stmt.order_by(order_col.desc() if reverse else order_col.asc())

            books = [self._book_to_domain(r) for r in session.scalars(stmt).all()]

        q = search_query.strip().lower()
        if q:
            books = [
                b for b in books
                if q in b.entity_id.lower()
                or q in b.title.lower()
                or q in b.author.lower()
            ]
        return books

    def get_loans_joined(self) -> list[dict]:
        """Запрос 3: JOIN связанных таблиц (loans + readers + books + book_copies)."""
        with self.session_factory() as session:
            stmt = (
                select(
                    LoanORM.entity_id,
                    LoanORM.issued_at,
                    LoanORM.due_date,
                    LoanORM.returned,
                    LoanORM.accrued_fine,
                    ReaderORM.name.label("reader_name"),
                    ReaderORM.email.label("reader_email"),
                    BookORM.title.label("book_title"),
                    BookORM.book_type.label("book_type"),
                    BookCopyORM.inventory_number.label("inventory_number"),
                )
                .join(ReaderORM, LoanORM.reader_id == ReaderORM.entity_id)
                .join(BookORM, LoanORM.book_id == BookORM.entity_id)
                .join(BookCopyORM, LoanORM.copy_id == BookCopyORM.entity_id)
                .order_by(LoanORM.issued_at.desc())
            )
            rows = session.execute(stmt).all()
            return [
                {
                    "loan_id": r.entity_id,
                    "reader_name": r.reader_name,
                    "reader_email": r.reader_email,
                    "book_title": r.book_title,
                    "book_type": r.book_type,
                    "inventory_number": r.inventory_number,
                    "issued_at": r.issued_at,
                    "due_date": r.due_date,
                    "returned": r.returned,
                    "accrued_fine": Decimal(str(r.accrued_fine)).quantize(Decimal("0.01")),
                }
                for r in rows
            ]

    def get_grouped_book_stats(self) -> list[dict]:
        """Запрос 4: Группировка (GROUP BY) с агрегатными функциями COUNT и SUM через подзапросы."""
        with self.session_factory() as session:
            copies_subq = (
                select(
                    BookCopyORM.book_id.label("book_id"),
                    func.count(BookCopyORM.entity_id).label("copies_count"),
                )
                .group_by(BookCopyORM.book_id)
                .subquery()
            )

            loans_subq = (
                select(
                    LoanORM.book_id.label("book_id"),
                    func.count(LoanORM.entity_id).label("loans_count"),
                    func.coalesce(func.sum(LoanORM.accrued_fine), 0).label("total_fines"),
                )
                .group_by(LoanORM.book_id)
                .subquery()
            )

            stmt = (
                select(
                    BookORM.entity_id,
                    BookORM.title,
                    BookORM.book_type,
                    func.coalesce(copies_subq.c.copies_count, 0).label("copies_count"),
                    func.coalesce(loans_subq.c.loans_count, 0).label("loans_count"),
                    func.coalesce(loans_subq.c.total_fines, 0).label("total_fines"),
                )
                .outerjoin(copies_subq, copies_subq.c.book_id == BookORM.entity_id)
                .outerjoin(loans_subq, loans_subq.c.book_id == BookORM.entity_id)
                .order_by(
                    func.coalesce(loans_subq.c.loans_count, 0).desc(),
                    BookORM.title.asc(),
                )
            )
            rows = session.execute(stmt).all()
            return [
                {
                    "book_id": r.entity_id,
                    "title": r.title,
                    "book_type": r.book_type,
                    "copies_count": int(r.copies_count or 0),
                    "loans_count": int(r.loans_count or 0),
                    "total_fines": Decimal(str(r.total_fines)).quantize(Decimal("0.01")),
                }
                for r in rows
            ]

    def get_loans_paginated(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[Loan], int]:
        """Запрос 5: Фильтрация по диапазону дат и пагинация (LIMIT / OFFSET)."""
        if page < 1 or page_size < 1:
            raise ValueError("Номер страницы и размер страницы должны быть >= 1.")

        with self.session_factory() as session:
            conditions = []
            if date_from is not None:
                conditions.append(LoanORM.issued_at >= datetime.combine(date_from, datetime.min.time()))
            if date_to is not None:
                conditions.append(LoanORM.issued_at <= datetime.combine(date_to, datetime.max.time()))

            count_stmt = select(func.count(LoanORM.entity_id))
            data_stmt = select(LoanORM).order_by(LoanORM.issued_at.desc())

            if conditions:
                predicate = and_(*conditions)
                count_stmt = count_stmt.where(predicate)
                data_stmt = data_stmt.where(predicate)

            total_count = int(session.scalar(count_stmt) or 0)
            offset = (page - 1) * page_size
            rows = session.scalars(data_stmt.limit(page_size).offset(offset)).all()
            return [self._loan_to_domain(r) for r in rows], total_count

    # --- Транзакционные предметные операции с откатом (rollback) ---

    @staticmethod
    def _next_id(session: Session, model_cls, prefix: str) -> str:
        pk_col = getattr(model_cls, "entity_id", None) or getattr(model_cls, "operation_id")
        existing = session.scalars(select(pk_col)).all()
        nums = [
            int(val.split("-")[1])
            for val in existing
            if isinstance(val, str) and val.startswith(prefix) and val.split("-")[1].isdigit()
        ]
        next_num = (max(nums) + 1) if nums else (len(existing) + 1)
        return f"{prefix}{next_num:04d}"

    def issue_copy_tx(
        self,
        reader_id: str,
        copy_id: str,
        issued_at: datetime | None = None,
        simulate_error_mid_tx: bool = False,
    ) -> Loan:
        """Транзакция 1: Выдача экземпляра с проверкой очереди бронирования и откатом при сбое."""
        with self.session_factory() as session:
            with session.begin():
                reader_row = session.get(ReaderORM, reader_id)
                if reader_row is None:
                    raise EntityNotFoundError(f"Читатель '{reader_id}' не найден.")

                copy_row = session.get(BookCopyORM, copy_id)
                if copy_row is None:
                    raise EntityNotFoundError(f"Экземпляр '{copy_id}' не найден.")

                book_row = session.get(BookORM, copy_row.book_id)
                if book_row is None:
                    raise EntityNotFoundError(f"Книга '{copy_row.book_id}' не найдена.")

                if not copy_row.is_available:
                    raise BookNotAvailableError(
                        f"Экземпляр '{copy_id}' (книга «{book_row.title}») уже выдан и недоступен."
                    )

                # Проверяем, не закреплён ли экземпляр за другим читателем по активной брони
                assigned_res = session.scalar(
                    select(ReservationORM).where(
                        and_(
                            ReservationORM.assigned_copy_id == copy_id,
                            ReservationORM.status == "ACTIVE",
                        )
                    )
                )
                if assigned_res is not None and assigned_res.reader_id != reader_id:
                    raise BookNotAvailableError(
                        f"Экземпляр '{copy_id}' зарезервирован по брони {assigned_res.entity_id} "
                        f"за читателем '{assigned_res.reader_id}'."
                    )

                now = issued_at or datetime.now()
                domain_book = self._book_to_domain(book_row)
                due_date = now.date() + timedelta(days=domain_book.get_loan_period())
                loan_id = self._next_id(session, LoanORM, "LOAN-")
                op_id = self._next_id(session, OperationLogORM, "OP-")

                # Шаг 1: изменяем доступность экземпляра
                copy_row.is_available = False

                if simulate_error_mid_tx:
                    raise RuntimeError("Искусственный сбой в середине транзакции выдачи.")

                # Шаг 2: если у читателя была активная бронь на этот экземпляр/книгу — закрываем её
                target_res = assigned_res
                if target_res is None:
                    target_res = session.scalar(
                        select(ReservationORM).where(
                            and_(
                                ReservationORM.book_id == book_row.entity_id,
                                ReservationORM.reader_id == reader_id,
                                ReservationORM.status == "ACTIVE",
                            )
                        )
                    )
                if target_res is not None:
                    target_res.status = "FULFILLED"
                    target_res.assigned_copy_id = copy_id
                    target_res.history_json = self._append_history_json(
                        target_res.history_json,
                        f"Бронь {target_res.entity_id} выполнена при выдаче {loan_id}",
                    )

                # Шаг 3: создаём запись о выдаче и обновляем локальную историю сущностей
                event = (
                    f"Выдача {loan_id}: экземпляр {copy_id} («{book_row.title}») "
                    f"выдан читателю {reader_row.name} до {due_date.isoformat()}"
                )
                copy_row.history_json = self._append_history_json(copy_row.history_json, event)
                reader_row.history_json = self._append_history_json(reader_row.history_json, event)
                book_row.history_json = self._append_history_json(book_row.history_json, event)

                loan_row = LoanORM(
                    entity_id=loan_id,
                    reader_id=reader_id,
                    copy_id=copy_id,
                    book_id=book_row.entity_id,
                    issued_at=now,
                    due_date=due_date,
                    returned_at=None,
                    extensions_count=0,
                    accrued_fine=Decimal("0.00"),
                    returned=False,
                    history_json=json.dumps([event], ensure_ascii=False),
                )
                session.add(loan_row)

                # Шаг 4: фиксируем запись в общем журнале операций
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=now,
                        action_type="ISSUE_COPY",
                        affected_entities_json=json.dumps(
                            [f"loan:{loan_id}", f"copy:{copy_id}", f"reader:{reader_id}"],
                            ensure_ascii=False,
                        ),
                        details=event,
                    )
                )

        return self.get_loan(loan_id)

    def return_copy_tx(
        self,
        loan_id: str,
        returned_at: datetime | None = None,
    ) -> Decimal:
        """Транзакция 2: Возврат экземпляра, расчёт штрафа по FineStrategy и автоназначение брони."""
        with self.session_factory() as session:
            with session.begin():
                loan_row = session.get(LoanORM, loan_id)
                if loan_row is None:
                    raise EntityNotFoundError(f"Выдача '{loan_id}' не найдена.")
                if loan_row.returned:
                    raise DuplicateReturnError(
                        f"Ошибка: Выдача '{loan_id}' уже закрыта, повторный возврат невозможен."
                    )

                copy_row = session.get(BookCopyORM, loan_row.copy_id)
                reader_row = session.get(ReaderORM, loan_row.reader_id)
                book_row = session.get(BookORM, loan_row.book_id)
                if copy_row is None or reader_row is None or book_row is None:
                    raise EntityNotFoundError("Связанные сущности выдачи не найдены в БД.")

                now = returned_at or datetime.now()
                overdue_days = max(0, (now.date() - loan_row.due_date).days)
                domain_book = self._book_to_domain(book_row)
                calculated_fine = self.fine_strategy.calculate_fine(domain_book, overdue_days)
                current_fine = Decimal(str(loan_row.accrued_fine)).quantize(Decimal("0.01"))
                final_fine = max(current_fine, calculated_fine)

                loan_row.returned = True
                loan_row.returned_at = now
                loan_row.accrued_fine = final_fine
                copy_row.is_available = True

                event = (
                    f"Возврат {loan_id}: экземпляр {copy_row.entity_id} («{book_row.title}») "
                    f"возвращён читателем {reader_row.name}. Просрочка: {overdue_days} дн., "
                    f"штраф ({self.fine_strategy.key}): {final_fine} тенге"
                )
                loan_row.history_json = self._append_history_json(loan_row.history_json, event)
                copy_row.history_json = self._append_history_json(copy_row.history_json, event)
                reader_row.history_json = self._append_history_json(reader_row.history_json, event)
                book_row.history_json = self._append_history_json(book_row.history_json, event)

                op_id = self._next_id(session, OperationLogORM, "OP-")
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=now,
                        action_type="RETURN_COPY",
                        affected_entities_json=json.dumps(
                            [
                                f"loan:{loan_id}",
                                f"copy:{copy_row.entity_id}",
                                f"reader:{reader_row.entity_id}",
                            ],
                            ensure_ascii=False,
                        ),
                        details=event,
                    )
                )

                # Автоматически закрепляем возвращённый экземпляр за первым ожидающим в очереди бронирования
                next_res = session.scalar(
                    select(ReservationORM)
                    .where(
                        and_(
                            ReservationORM.book_id == book_row.entity_id,
                            ReservationORM.status == "ACTIVE",
                            ReservationORM.assigned_copy_id.is_(None),
                        )
                    )
                    .order_by(ReservationORM.created_at.asc(), ReservationORM.entity_id.asc())
                )
                if next_res is not None:
                    next_res.assigned_copy_id = copy_row.entity_id
                    res_reader = session.get(ReaderORM, next_res.reader_id)
                    r_name = res_reader.name if res_reader else next_res.reader_id
                    res_event = (
                        f"Экземпляр {copy_row.entity_id} («{book_row.title}») автоматически закреплён "
                        f"по брони {next_res.entity_id} за читателем {r_name}"
                    )
                    next_res.history_json = self._append_history_json(next_res.history_json, res_event)
                    copy_row.history_json = self._append_history_json(copy_row.history_json, res_event)
                    if res_reader is not None:
                        res_reader.history_json = self._append_history_json(
                            res_reader.history_json, res_event
                        )
                    res_op_id = self._next_id(session, OperationLogORM, "OP-")
                    session.add(
                        OperationLogORM(
                            operation_id=res_op_id,
                            timestamp=now,
                            action_type="RESERVATION_ASSIGNED",
                            affected_entities_json=json.dumps(
                                [
                                    f"reservation:{next_res.entity_id}",
                                    f"copy:{copy_row.entity_id}",
                                    f"reader:{next_res.reader_id}",
                                ],
                                ensure_ascii=False,
                            ),
                            details=res_event,
                        )
                    )

                return final_fine

    def extend_loan_tx(
        self,
        loan_id: str,
        extra_days: int,
        current_date: date | None = None,
    ) -> Loan:
        """Транзакция 3: Продление срока выдачи с проверкой лимита и отсутствия просрочки."""
        if isinstance(extra_days, bool) or not isinstance(extra_days, int) or extra_days <= 0:
            raise LoanExtensionError("Количество дней продления должно быть положительным целым числом.")

        check_date = current_date or date.today()
        with self.session_factory() as session:
            with session.begin():
                loan_row = session.get(LoanORM, loan_id)
                if loan_row is None:
                    raise EntityNotFoundError(f"Выдача '{loan_id}' не найдена.")
                if loan_row.returned:
                    raise LoanExtensionError(f"Нельзя продлить уже закрытую выдачу '{loan_id}'.")
                if loan_row.extensions_count >= self.MAX_EXTENSIONS:
                    raise LoanExtensionError(
                        f"Превышен лимит продлений ({self.MAX_EXTENSIONS}) для выдачи '{loan_id}'."
                    )
                if check_date > loan_row.due_date:
                    raise LoanExtensionError(
                        f"Нельзя продлить просроченную выдачу '{loan_id}' "
                        f"(срок истёк {loan_row.due_date.isoformat()})."
                    )

                old_due = loan_row.due_date
                loan_row.due_date = old_due + timedelta(days=extra_days)
                loan_row.extensions_count += 1

                event = (
                    f"Продление {loan_id}: срок сдвинут с {old_due.isoformat()} "
                    f"на {loan_row.due_date.isoformat()} (+{extra_days} дн.)"
                )
                loan_row.history_json = self._append_history_json(loan_row.history_json, event)
                reader_row = session.get(ReaderORM, loan_row.reader_id)
                copy_row = session.get(BookCopyORM, loan_row.copy_id)
                if reader_row:
                    reader_row.history_json = self._append_history_json(reader_row.history_json, event)
                if copy_row:
                    copy_row.history_json = self._append_history_json(copy_row.history_json, event)

                op_id = self._next_id(session, OperationLogORM, "OP-")
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=datetime.now(),
                        action_type="EXTEND_LOAN",
                        affected_entities_json=json.dumps(
                            [
                                f"loan:{loan_id}",
                                f"copy:{loan_row.copy_id}",
                                f"reader:{loan_row.reader_id}",
                            ],
                            ensure_ascii=False,
                        ),
                        details=event,
                    )
                )

        return self.get_loan(loan_id)

    def accrue_overdue_tx(self, as_of_date: date | None = None) -> list[Loan]:
        """Транзакция 4: Пакетное начисление штрафов по всем активным просроченным выдачам."""
        target_date = as_of_date or date.today()
        updated_ids: list[str] = []

        with self.session_factory() as session:
            with session.begin():
                stmt = select(LoanORM).where(
                    and_(LoanORM.returned.is_(False), LoanORM.due_date < target_date)
                )
                overdue_rows = session.scalars(stmt).all()

                for loan_row in overdue_rows:
                    book_row = session.get(BookORM, loan_row.book_id)
                    if book_row is None:
                        continue
                    overdue_days = (target_date - loan_row.due_date).days
                    domain_book = self._book_to_domain(book_row)
                    new_fine = self.fine_strategy.calculate_fine(domain_book, overdue_days)
                    loan_row.accrued_fine = new_fine
                    updated_ids.append(loan_row.entity_id)

                    event = (
                        f"Начисление просрочки {loan_row.entity_id}: {overdue_days} дн., "
                        f"текущий штраф ({self.fine_strategy.key}) {new_fine} тенге"
                    )
                    loan_row.history_json = self._append_history_json(loan_row.history_json, event)
                    op_id = self._next_id(session, OperationLogORM, "OP-")
                    session.add(
                        OperationLogORM(
                            operation_id=op_id,
                            timestamp=datetime.now(),
                            action_type="ACCRUE_OVERDUE",
                            affected_entities_json=json.dumps(
                                [f"loan:{loan_row.entity_id}", f"reader:{loan_row.reader_id}"],
                                ensure_ascii=False,
                            ),
                            details=event,
                        )
                    )

        return [self.get_loan(lid) for lid in updated_ids]

    # --- Очередь бронирования (Reservation) ---

    def create_reservation_tx(
        self,
        reader_id: str,
        book_id: str,
        created_at: datetime | None = None,
    ) -> Reservation:
        """Создаёт бронь в очереди, если все экземпляры книги сейчас заняты."""
        with self.session_factory() as session:
            with session.begin():
                reader_row = session.get(ReaderORM, reader_id)
                if reader_row is None:
                    raise EntityNotFoundError(f"Читатель '{reader_id}' не найден.")

                book_row = session.get(BookORM, book_id)
                if book_row is None:
                    raise EntityNotFoundError(f"Книга '{book_id}' не найдена.")

                total_copies = session.scalar(
                    select(func.count(BookCopyORM.entity_id)).where(BookCopyORM.book_id == book_id)
                ) or 0
                if total_copies == 0:
                    raise ReservationError(
                        f"Нельзя забронировать книгу «{book_row.title}»: в фонде нет ни одного экземпляра."
                    )

                reserved_copy_ids = select(ReservationORM.assigned_copy_id).where(
                    and_(
                        ReservationORM.book_id == book_id,
                        ReservationORM.status == "ACTIVE",
                        ReservationORM.assigned_copy_id.is_not(None),
                    )
                )
                free_unreserved = session.scalar(
                    select(func.count(BookCopyORM.entity_id)).where(
                        and_(
                            BookCopyORM.book_id == book_id,
                            BookCopyORM.is_available.is_(True),
                            BookCopyORM.entity_id.notin_(reserved_copy_ids),
                        )
                    )
                ) or 0
                if free_unreserved > 0:
                    raise ReservationError(
                        f"У книги «{book_row.title}» есть свободные экземпляры ({free_unreserved} шт.) — "
                        f"оформите выдачу напрямую без постановки в очередь."
                    )

                duplicate_res = session.scalar(
                    select(ReservationORM).where(
                        and_(
                            ReservationORM.book_id == book_id,
                            ReservationORM.reader_id == reader_id,
                            ReservationORM.status == "ACTIVE",
                        )
                    )
                )
                if duplicate_res is not None:
                    raise ReservationError(
                        f"Читатель {reader_row.name} уже стоит в очереди на книгу «{book_row.title}» "
                        f"(бронь {duplicate_res.entity_id})."
                    )

                now = created_at or datetime.now()
                res_id = self._next_id(session, ReservationORM, "RES-")
                event = (
                    f"Бронь {res_id}: читатель {reader_row.name} добавлен в очередь "
                    f"на книгу «{book_row.title}»"
                )
                reader_row.history_json = self._append_history_json(reader_row.history_json, event)
                book_row.history_json = self._append_history_json(book_row.history_json, event)

                session.add(
                    ReservationORM(
                        entity_id=res_id,
                        book_id=book_id,
                        reader_id=reader_id,
                        created_at=now,
                        status="ACTIVE",
                        assigned_copy_id=None,
                        history_json=json.dumps([event], ensure_ascii=False),
                    )
                )

                op_id = self._next_id(session, OperationLogORM, "OP-")
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=now,
                        action_type="CREATE_RESERVATION",
                        affected_entities_json=json.dumps(
                            [f"reservation:{res_id}", f"book:{book_id}", f"reader:{reader_id}"],
                            ensure_ascii=False,
                        ),
                        details=event,
                    )
                )

        return self.get_reservation(res_id)

    def cancel_reservation_tx(self, reservation_id: str) -> Reservation:
        """Отменяет активную бронь и при наличии закреплённого экземпляра передаёт его следующему в очереди."""
        with self.session_factory() as session:
            with session.begin():
                res_row = session.get(ReservationORM, reservation_id)
                if res_row is None:
                    raise EntityNotFoundError(f"Бронирование '{reservation_id}' не найдено.")
                if res_row.status != "ACTIVE":
                    raise ReservationError(
                        f"Нельзя отменить бронирование '{reservation_id}' со статусом '{res_row.status}'."
                    )

                freed_copy_id = res_row.assigned_copy_id
                res_row.status = "CANCELLED"
                res_row.assigned_copy_id = None
                now = datetime.now()

                event = f"Отмена брони {reservation_id} по книге {res_row.book_id}"
                res_row.history_json = self._append_history_json(res_row.history_json, event)

                op_id = self._next_id(session, OperationLogORM, "OP-")
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=now,
                        action_type="CANCEL_RESERVATION",
                        affected_entities_json=json.dumps(
                            [f"reservation:{reservation_id}", f"reader:{res_row.reader_id}"],
                            ensure_ascii=False,
                        ),
                        details=event,
                    )
                )

                if freed_copy_id is not None:
                    next_res = session.scalar(
                        select(ReservationORM)
                        .where(
                            and_(
                                ReservationORM.book_id == res_row.book_id,
                                ReservationORM.status == "ACTIVE",
                                ReservationORM.assigned_copy_id.is_(None),
                            )
                        )
                        .order_by(ReservationORM.created_at.asc(), ReservationORM.entity_id.asc())
                    )
                    if next_res is not None:
                        next_res.assigned_copy_id = freed_copy_id
                        reassign_event = (
                            f"Освободившийся экземпляр {freed_copy_id} переназначен "
                            f"по очереди на бронь {next_res.entity_id}"
                        )
                        next_res.history_json = self._append_history_json(
                            next_res.history_json, reassign_event
                        )

        return self.get_reservation(reservation_id)

    # --- Идемпотентный импорт из JSON в SQLite без дубликатов ---

    def import_from_json_tx(
        self,
        books: dict[str, Book],
        copies: dict[str, BookCopy],
        readers: dict[str, Reader],
        loans: dict[str, Loan],
        operation_logs: list[OperationRecord],
    ) -> dict[str, int]:
        """Переносит данные из JSON в SQLite одной транзакцией, пропуская существующие записи."""
        imported = {"books": 0, "copies": 0, "readers": 0, "loans": 0, "logs": 0}

        with self.session_factory() as session:
            with session.begin():
                for book in books.values():
                    if session.get(BookORM, book.entity_id) is None:
                        session.add(
                            BookORM(
                                entity_id=book.entity_id,
                                book_type=book.__class__.__name__,
                                title=book.title,
                                author=book.author,
                                year=book.year,
                                pages=book.pages,
                                price=book.price,
                                cover_type=getattr(book, "cover_type", None),
                                file_format=getattr(book, "file_format", None),
                                duration_hours=getattr(book, "duration_hours", None),
                                history_json=json.dumps(book.get_history(), ensure_ascii=False),
                            )
                        )
                        imported["books"] += 1

                for copy in copies.values():
                    exists_by_id = session.get(BookCopyORM, copy.entity_id) is not None
                    exists_by_inv = (
                        session.scalar(
                            select(BookCopyORM).where(
                                BookCopyORM.inventory_number == copy.inventory_number
                            )
                        )
                        is not None
                    )
                    if not exists_by_id and not exists_by_inv:
                        session.add(
                            BookCopyORM(
                                entity_id=copy.entity_id,
                                book_id=copy.book_id,
                                inventory_number=copy.inventory_number,
                                is_available=copy.is_available,
                                condition=copy.condition,
                                history_json=json.dumps(copy.get_history(), ensure_ascii=False),
                            )
                        )
                        imported["copies"] += 1

                for reader in readers.values():
                    exists_by_id = session.get(ReaderORM, reader.entity_id) is not None
                    exists_by_email = (
                        session.scalar(
                            select(ReaderORM).where(ReaderORM.email == reader.email)
                        )
                        is not None
                    )
                    if not exists_by_id and not exists_by_email:
                        session.add(
                            ReaderORM(
                                entity_id=reader.entity_id,
                                name=reader.name,
                                email=reader.email,
                                history_json=json.dumps(reader.get_history(), ensure_ascii=False),
                            )
                        )
                        imported["readers"] += 1

                for loan in loans.values():
                    if session.get(LoanORM, loan.entity_id) is None:
                        session.add(
                            LoanORM(
                                entity_id=loan.entity_id,
                                reader_id=loan.reader_id,
                                copy_id=loan.copy_id,
                                book_id=loan.book_id,
                                issued_at=loan.issued_at,
                                due_date=loan.due_date,
                                returned_at=loan.returned_at,
                                extensions_count=loan.extensions_count,
                                accrued_fine=loan.accrued_fine,
                                returned=loan.returned,
                                history_json=json.dumps(loan.get_history(), ensure_ascii=False),
                            )
                        )
                        imported["loans"] += 1

                for rec in operation_logs:
                    if session.get(OperationLogORM, rec.operation_id) is None:
                        session.add(
                            OperationLogORM(
                                operation_id=rec.operation_id,
                                timestamp=rec.timestamp,
                                action_type=rec.action_type,
                                affected_entities_json=json.dumps(
                                    rec.affected_entities, ensure_ascii=False
                                ),
                                details=rec.details,
                            )
                        )
                        imported["logs"] += 1

        return imported

    # --- Транзакционная синхронизация с внешним HTTP API (ПР №10) ---

    def sync_external_catalog_tx(
        self,
        source_name: str,
        items: list[dict],
    ) -> dict[str, int]:
        """Транзакционная синхронизация книг и экземпляров из внешнего API с созданием через BookFactory."""
        stats = {"books_added": 0, "books_updated": 0, "copies_added": 0}

        with self.session_factory() as session:
            with session.begin():
                for item in items:
                    book_id = item["book_id"]
                    domain_book = BookFactory.create_from_dict(
                        {
                            "entity_id": book_id,
                            "book_type": item["book_type"],
                            "title": item["title"],
                            "author": item["author"],
                            "year": int(item["year"]),
                            "pages": int(item["pages"]),
                            "price": item["price"],
                            "extra": item.get("extra"),
                        }
                    )
                    existing_book = session.get(BookORM, book_id)

                    if existing_book is None:
                        book_row = BookORM(
                            entity_id=domain_book.entity_id,
                            book_type=domain_book.__class__.__name__,
                            title=domain_book.title,
                            author=domain_book.author,
                            year=domain_book.year,
                            pages=domain_book.pages,
                            price=domain_book.price,
                            cover_type=getattr(domain_book, "cover_type", None),
                            file_format=getattr(domain_book, "file_format", None),
                            duration_hours=getattr(domain_book, "duration_hours", None),
                            history_json=json.dumps(
                                [f"Импортировано из внешнего источника: {source_name}"],
                                ensure_ascii=False,
                            ),
                        )
                        session.add(book_row)
                        stats["books_added"] += 1
                    else:
                        existing_book.title = domain_book.title
                        existing_book.author = domain_book.author
                        existing_book.year = domain_book.year
                        existing_book.pages = domain_book.pages
                        existing_book.price = domain_book.price
                        existing_book.history_json = self._append_history_json(
                            existing_book.history_json,
                            f"Обновлено при синхронизации с {source_name}",
                        )
                        stats["books_updated"] += 1

                    for copy_data in item.get("copies", []):
                        copy_id = copy_data["copy_id"]
                        inv_num = copy_data["inventory_number"]
                        exists_id = session.get(BookCopyORM, copy_id) is not None
                        exists_inv = (
                            session.scalar(
                                select(BookCopyORM).where(BookCopyORM.inventory_number == inv_num)
                            )
                            is not None
                        )
                        if not exists_id and not exists_inv:
                            session.add(
                                BookCopyORM(
                                    entity_id=copy_id,
                                    book_id=book_id,
                                    inventory_number=inv_num,
                                    is_available=True,
                                    condition=copy_data.get("condition", "Отличное"),
                                    history_json=json.dumps(
                                        [f"Экземпляр добавлен из {source_name}"],
                                        ensure_ascii=False,
                                    ),
                                )
                            )
                            stats["copies_added"] += 1

                op_id = self._next_id(session, OperationLogORM, "OP-")
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=datetime.now(),
                        action_type="SYNC_EXTERNAL_API",
                        affected_entities_json=json.dumps(
                            [f"book:{it['book_id']}" for it in items],
                            ensure_ascii=False,
                        ),
                        details=(
                            f"Синхронизация с '{source_name}': добавлено книг={stats['books_added']}, "
                            f"обновлено={stats['books_updated']}, новых экземпляров={stats['copies_added']}"
                        ),
                    )
                )

        return stats

    def log_custom_operation_tx(
        self,
        action_type: str,
        affected_entities: list[str],
        details: str,
    ) -> None:
        """Записывает событие фоновой или сервисной операции в журнал SQLite."""
        with self.session_factory() as session:
            with session.begin():
                op_id = self._next_id(session, OperationLogORM, "OP-")
                session.add(
                    OperationLogORM(
                        operation_id=op_id,
                        timestamp=datetime.now(),
                        action_type=action_type,
                        affected_entities_json=json.dumps(affected_entities, ensure_ascii=False),
                        details=details,
                    )
                )