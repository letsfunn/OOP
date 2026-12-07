from abc import ABC, abstractmethod
from datetime import datetime


class BaseEntity(ABC):
    """Абстрактный базовый класс для всех сущностей предметной области."""

    def __init__(self, entity_id: str):
        if not isinstance(entity_id, str) or not entity_id.strip():
            raise ValueError("Идентификатор entity_id должен быть непустой строкой.")
        self.entity_id = entity_id.strip()

    @abstractmethod
    def to_dict(self) -> dict:
        """Сериализует объект в словарь для сохранения в JSON."""
        pass

    @abstractmethod
    def get_summary(self) -> str:
        """Возвращает краткое человекочитаемое описание сущности."""
        pass


class HistoryMixin:
    """Миксин для хранения локального журнала событий объекта."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.history: list[str] = []

    def add_history(self, message: str) -> None:
        self.history.append(message)

    def get_history(self) -> list[str]:
        return list(self.history)


class OperationRecord:
    """Запись в общем журнале предметных операций."""

    def __init__(
        self,
        operation_id: str,
        action_type: str,
        affected_entities: list[str],
        details: str,
        timestamp: datetime | None = None,
    ):
        self.operation_id = operation_id
        self.timestamp = timestamp or datetime.now()
        self.action_type = action_type
        self.affected_entities = list(affected_entities)
        self.details = details

    def to_dict(self) -> dict:
        return {
            "operation_id": self.operation_id,
            "timestamp": self.timestamp.isoformat(),
            "action_type": self.action_type,
            "affected_entities": list(self.affected_entities),
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "OperationRecord":
        return cls(
            operation_id=data["operation_id"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            action_type=data["action_type"],
            affected_entities=list(data.get("affected_entities", [])),
            details=data["details"],
        )

    def __str__(self) -> str:
        entities_str = ", ".join(self.affected_entities)
        return (
            f"[{self.timestamp.strftime('%Y-%m-%d %H:%M:%S')}] "
            f"{self.operation_id} | {self.action_type} | "
            f"Затронуты: [{entities_str}] — {self.details}"
        )