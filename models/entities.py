from datetime import date, datetime
from decimal import Decimal
from models.base import BaseEntity, HistoryMixin


class BookCopy(HistoryMixin, BaseEntity):
    """Сущность: Конкретный экземпляр книги (связь один-ко-многим с Book)."""

    def __init__(
        self,
        entity_id: str,
        book_id: str,
        inventory_number: str,
        is_available: bool = True,
        condition: str = "Хорошее",
    ):
        super().__init__(entity_id)
        if not book_id or not book_id.strip():
            raise ValueError("book_id обязателен для экземпляра книги.")
        if not inventory_number or not inventory_number.strip():
            raise ValueError("Инвентарный номер не может быть пустым.")

        self.book_id = book_id.strip()
        self.inventory_number = inventory_number.strip()
        self.is_available = bool(is_available)
        self.condition = condition

    def get_summary(self) -> str:
        status = "Доступен" if self.is_available else "Выдан"
        return (
            f"Экземпляр [{self.entity_id}] (Инв. № {self.inventory_number}, "
            f"Книга: {self.book_id}) | Статус: {status}"
        )

    def to_dict(self) -> dict:
        return {
            "type": "BookCopy",
            "entity_id": self.entity_id,
            "book_id": self.book_id,
            "inventory_number": self.inventory_number,
            "is_available": self.is_available,
            "condition": self.condition,
            "history": self.get_history(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BookCopy":
        obj = cls(
            entity_id=data["entity_id"],
            book_id=data["book_id"],
            inventory_number=data["inventory_number"],
            is_available=bool(data["is_available"]),
            condition=data.get("condition", "Хорошее"),
        )
        obj.history = list(data.get("history", []))
        return obj

    def __str__(self) -> str:
        return self.get_summary()


class Reader(HistoryMixin, BaseEntity):
    """Сущность: Читатель библиотеки."""

    def __init__(
        self,
        entity_id: str,
        name: str,
        email: str,
        active_loan_ids: list[str] | None = None,
    ):
        super().__init__(entity_id)
        if not name or not name.strip():
            raise ValueError("Имя читателя не может быть пустым.")
        if "@" not in email:
            raise ValueError(f"Некорректный email читателя: {email}")

        self.name = name.strip()
        self.email = email.strip()
        self.active_loan_ids: list[str] = list(active_loan_ids) if active_loan_ids else []

    def get_summary(self) -> str:
        return (
            f"Читатель [{self.entity_id}]: {self.name} ({self.email}) | "
            f"Активных выдач: {len(self.active_loan_ids)}"
        )

    def to_dict(self) -> dict:
        return {
            "type": "Reader",
            "entity_id": self.entity_id,
            "name": self.name,
            "email": self.email,
            "active_loan_ids": list(self.active_loan_ids),
            "history": self.get_history(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Reader":
        obj = cls(
            entity_id=data["entity_id"],
            name=data["name"],
            email=data["email"],
            active_loan_ids=list(data.get("active_loan_ids", [])),
        )
        obj.history = list(data.get("history", []))
        return obj

    def __str__(self) -> str:
        return self.get_summary()


class Loan(HistoryMixin, BaseEntity):
    """Сущность композиции: Выдача экземпляра книги читателю."""

    def __init__(
        self,
        entity_id: str,
        reader_id: str,
        copy_id: str,
        book_id: str,
        issued_at: datetime,
        due_date: date,
        returned_at: datetime | None = None,
        extensions_count: int = 0,
        accrued_fine: Decimal = Decimal("0.00"),
        returned: bool = False,
    ):
        super().__init__(entity_id)
        self.reader_id = reader_id
        self.copy_id = copy_id
        self.book_id = book_id
        self.issued_at = issued_at
        self.due_date = due_date
        self.returned_at = returned_at
        self.extensions_count = extensions_count
        self.accrued_fine = Decimal(str(accrued_fine)).quantize(Decimal("0.01"))
        self.returned = bool(returned)

    def get_summary(self) -> str:
        status = (
            f"Возвращена ({self.returned_at.strftime('%Y-%m-%d')})"
            if self.returned and self.returned_at
            else f"Активна до {self.due_date.isoformat()}"
        )
        return (
            f"Выдача [{self.entity_id}]: Читатель={self.reader_id}, "
            f"Экземпляр={self.copy_id} | {status} | Штраф: {self.accrued_fine} тенге"
        )

    def to_dict(self) -> dict:
        return {
            "type": "Loan",
            "entity_id": self.entity_id,
            "reader_id": self.reader_id,
            "copy_id": self.copy_id,
            "book_id": self.book_id,
            "issued_at": self.issued_at.isoformat(),
            "due_date": self.due_date.isoformat(),
            "returned_at": self.returned_at.isoformat() if self.returned_at else None,
            "extensions_count": self.extensions_count,
            "accrued_fine": str(self.accrued_fine),
            "returned": self.returned,
            "history": self.get_history(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Loan":
        returned_at_raw = data.get("returned_at")
        obj = cls(
            entity_id=data["entity_id"],
            reader_id=data["reader_id"],
            copy_id=data["copy_id"],
            book_id=data["book_id"],
            issued_at=datetime.fromisoformat(data["issued_at"]),
            due_date=date.fromisoformat(data["due_date"]),
            returned_at=datetime.fromisoformat(returned_at_raw) if returned_at_raw else None,
            extensions_count=int(data.get("extensions_count", 0)),
            accrued_fine=Decimal(data.get("accrued_fine", "0.00")),
            returned=bool(data.get("returned", False)),
        )
        obj.history = list(data.get("history", []))
        return obj

    def __str__(self) -> str:
        return self.get_summary()

class Reservation(BaseEntity, HistoryMixin):
    """Запись в очереди бронирования на занятое издание."""

    ALLOWED_STATUSES = {"ACTIVE", "FULFILLED", "CANCELLED"}

    def __init__(
        self,
        entity_id: str,
        book_id: str,
        reader_id: str,
        created_at: datetime | None = None,
        status: str = "ACTIVE",
        assigned_copy_id: str | None = None,
    ):
        BaseEntity.__init__(self, entity_id)
        HistoryMixin.__init__(self)

        if not book_id or not book_id.strip():
            raise ValueError("ID книги для бронирования не может быть пустым.")
        if not reader_id or not reader_id.strip():
            raise ValueError("ID читателя для бронирования не может быть пустым.")
        if status not in self.ALLOWED_STATUSES:
            raise ValueError(f"Недопустимый статус бронирования: {status}")

        self.book_id = book_id.strip()
        self.reader_id = reader_id.strip()
        self.created_at = created_at or datetime.now()
        self.status = status
        self.assigned_copy_id = assigned_copy_id.strip() if assigned_copy_id else None

    def get_summary(self) -> str:
        copy_info = f"экз. {self.assigned_copy_id}" if self.assigned_copy_id else "ожидание возврата"
        return (
            f"Бронь {self.entity_id}: книга {self.book_id}, читатель {self.reader_id} "
            f"[{self.status}, {copy_info}]"
        )

    def to_dict(self) -> dict:
        return {
            "type": "Reservation",
            "entity_id": self.entity_id,
            "book_id": self.book_id,
            "reader_id": self.reader_id,
            "created_at": self.created_at.isoformat(),
            "status": self.status,
            "assigned_copy_id": self.assigned_copy_id,
            "history": self.get_history(),
        }