import json
import os
from datetime import datetime
from pathlib import Path
from models.base import OperationRecord
from models.books import Book
from models.entities import BookCopy, Reader, Loan


class JsonRepository:
    """Хранилище состояния библиотеки в JSON с атомарной записью и резервной копией."""

    SCHEMA_VERSION = 1

    def __init__(self, file_path: str | Path, backup_path: str | Path | None = None):
        self.file_path = Path(file_path)
        self.backup_path = (
            Path(backup_path)
            if backup_path is not None
            else self.file_path.parent / "backup.json"
        )

    def save(
        self,
        books: dict[str, Book],
        copies: dict[str, BookCopy],
        readers: dict[str, Reader],
        loans: dict[str, Loan],
        operation_logs: list[OperationRecord],
    ) -> None:
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "saved_at": datetime.now().isoformat(),
            "books": [book.to_dict() for book in books.values()],
            "copies": [copy.to_dict() for copy in copies.values()],
            "readers": [reader.to_dict() for reader in readers.values()],
            "loans": [loan.to_dict() for loan in loans.values()],
            "operation_logs": [rec.to_dict() for rec in operation_logs],
        }
        self._atomic_write(self.file_path, payload)
        self._atomic_write(self.backup_path, payload)

    @staticmethod
    def _atomic_write(target: Path, payload: dict) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)

    def load(self) -> tuple[
        dict[str, Book],
        dict[str, BookCopy],
        dict[str, Reader],
        dict[str, Loan],
        list[OperationRecord],
    ]:
        if not self.file_path.exists():
            return {}, {}, {}, {}, []

        with self.file_path.open("r", encoding="utf-8") as f:
            payload = json.load(f)

        version = payload.get("schema_version")
        if version != self.SCHEMA_VERSION:
            raise ValueError(f"Неподдерживаемая версия схемы JSON: {version}")

        books = {
            item["entity_id"]: Book.from_dict(item)
            for item in payload.get("books", [])
        }
        copies = {
            item["entity_id"]: BookCopy.from_dict(item)
            for item in payload.get("copies", [])
        }
        readers = {
            item["entity_id"]: Reader.from_dict(item)
            for item in payload.get("readers", [])
        }
        loans = {
            item["entity_id"]: Loan.from_dict(item)
            for item in payload.get("loans", [])
        }
        operation_logs = [
            OperationRecord.from_dict(item)
            for item in payload.get("operation_logs", [])
        ]

        self._validate_references(books, copies, readers, loans)
        return books, copies, readers, loans, operation_logs

    @staticmethod
    def _validate_references(
        books: dict[str, Book],
        copies: dict[str, BookCopy],
        readers: dict[str, Reader],
        loans: dict[str, Loan],
    ) -> None:
        for copy in copies.values():
            if copy.book_id not in books:
                raise ValueError(
                    f"Нарушена целостность JSON: экземпляр {copy.entity_id} ссылается на несуществующую книгу {copy.book_id}"
                )
        for loan in loans.values():
            if loan.reader_id not in readers:
                raise ValueError(
                    f"Нарушена целостность JSON: выдача {loan.entity_id} ссылается на несуществующего читателя {loan.reader_id}"
                )
            if loan.copy_id not in copies:
                raise ValueError(
                    f"Нарушена целостность JSON: выдача {loan.entity_id} ссылается на несуществующий экземпляр {loan.copy_id}"
                )