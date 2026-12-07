from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (
    String,
    Integer,
    Numeric,
    Boolean,
    DateTime,
    Date,
    Text,
    ForeignKey,
    CheckConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Базовый декларативный класс SQLAlchemy 2.x."""
    pass


class BookORM(Base):
    """Таблица изданий (полиморфное хранение PrintedBook, EBook, AudioBook)."""

    __tablename__ = "books"
    __table_args__ = (
        CheckConstraint("year > 0", name="ck_books_year_positive"),
        CheckConstraint("pages > 0", name="ck_books_pages_positive"),
        CheckConstraint("price >= 0", name="ck_books_price_non_negative"),
    )

    entity_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    book_type: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    author: Mapped[str] = mapped_column(String(255), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    pages: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    cover_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    file_format: Mapped[str | None] = mapped_column(String(50), nullable=True)
    duration_hours: Mapped[float | None] = mapped_column(nullable=True)
    history_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    # Связь 1:N — у одной книги может быть много экземпляров, выдач и броней
    copies: Mapped[list["BookCopyORM"]] = relationship(
        back_populates="book",
        cascade="save-update, merge",
    )
    loans: Mapped[list["LoanORM"]] = relationship(
        back_populates="book",
        cascade="save-update, merge",
    )
    reservations: Mapped[list["ReservationORM"]] = relationship(
        back_populates="book",
        cascade="save-update, merge",
    )


class BookCopyORM(Base):
    """Таблица конкретных экземпляров книг."""

    __tablename__ = "book_copies"

    entity_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    book_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("books.entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    inventory_number: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    condition: Mapped[str] = mapped_column(String(100), default="Хорошее", nullable=False)
    history_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    book: Mapped["BookORM"] = relationship(back_populates="copies")
    # Связь 1:N — один экземпляр может выдаваться многократно в разное время
    loans: Mapped[list["LoanORM"]] = relationship(
        back_populates="copy",
        cascade="save-update, merge",
    )


class ReaderORM(Base):
    """Таблица читателей библиотеки."""

    __tablename__ = "readers"

    entity_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    history_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    # Связь 1:N — у одного читателя может быть много выдач и заявок на бронь
    loans: Mapped[list["LoanORM"]] = relationship(
        back_populates="reader",
        cascade="save-update, merge",
    )
    reservations: Mapped[list["ReservationORM"]] = relationship(
        back_populates="reader",
        cascade="save-update, merge",
    )


class LoanORM(Base):
    """Таблица выдач экземпляров читателям."""

    __tablename__ = "loans"
    __table_args__ = (
        CheckConstraint("extensions_count >= 0", name="ck_loans_extensions_non_negative"),
        CheckConstraint("accrued_fine >= 0", name="ck_loans_fine_non_negative"),
    )

    entity_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    reader_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("readers.entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    copy_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("book_copies.entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    book_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("books.entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    extensions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    accrued_fine: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    returned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    history_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    reader: Mapped["ReaderORM"] = relationship(back_populates="loans")
    copy: Mapped["BookCopyORM"] = relationship(back_populates="loans")
    book: Mapped["BookORM"] = relationship(back_populates="loans")


class OperationLogORM(Base):
    """Таблица журнала предметных операций."""

    __tablename__ = "operation_logs"

    operation_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    affected_entities_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)


class ReservationORM(Base):
    """Таблица очереди бронирования книг (6-я таблица БД)."""

    __tablename__ = "reservations"

    entity_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    book_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("books.entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    reader_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("readers.entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE", nullable=False)
    assigned_copy_id: Mapped[str | None] = mapped_column(
        String(50),
        ForeignKey("book_copies.entity_id", ondelete="SET NULL"),
        nullable=True,
    )
    history_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    book: Mapped["BookORM"] = relationship(back_populates="reservations")
    reader: Mapped["ReaderORM"] = relationship(back_populates="reservations")