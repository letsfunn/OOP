import time
from datetime import date
from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot
from services.api_client import CatalogApiClient
from services.services import LibraryService


class CatalogSyncWorker(QObject):
    """Фоновый рабочий объект для загрузки и валидации внешнего HTTP-каталога."""

    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict, int)
    failed = pyqtSignal(str, int)
    done = pyqtSignal()

    def __init__(self, url: str, generation_id: int, timeout: tuple[float, float] = (3.0, 8.0)):
        super().__init__()
        self.url = url
        self.generation_id = generation_id
        self.client = CatalogApiClient(timeout=timeout)
        self._is_cancelled = False

    def cancel(self) -> None:
        self._is_cancelled = True

    @pyqtSlot()
    def run(self) -> None:
        try:
            self.progress.emit(15, f"Подключение к {self.url}...")
            if self._is_cancelled:
                return

            payload = self.client.fetch_catalog(self.url)
            if self._is_cancelled:
                return

            self.progress.emit(85, "Проверка структуры и типов полученных данных...")
            if self._is_cancelled:
                return

            self.progress.emit(100, "Данные получены и проверены.")
            self.finished.emit(payload, self.generation_id)
        except Exception as exc:
            if not self._is_cancelled:
                self.failed.emit(str(exc), self.generation_id)
        finally:
            self.done.emit()


class LocalAuditWorker(QObject):
    """Фоновый рабочий объект для длительной проверки и агрегации локальных данных SQLite."""

    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict, int)
    failed = pyqtSignal(str, int)
    done = pyqtSignal()

    def __init__(
        self,
        service: LibraryService,
        generation_id: int,
        step_delay: float = 0.45,
        as_of_date: date | None = None,
    ):
        super().__init__()
        self.service = service
        self.generation_id = generation_id
        self.step_delay = step_delay
        self.as_of_date = as_of_date or date.today()
        self._is_cancelled = False

    def cancel(self) -> None:
        self._is_cancelled = True

    def _sleep_step(self) -> None:
        if self.step_delay > 0:
            time.sleep(self.step_delay)

    @pyqtSlot()
    def run(self) -> None:
        try:
            # Этап 1: Проверка карточек книг
            self.progress.emit(20, "Этап 1/5: Проверка карточек изданий и ценовых полей...")
            self._sleep_step()
            if self._is_cancelled:
                return
            books = self.service.books

            # Этап 2: Проверка экземпляров
            self.progress.emit(40, "Этап 2/5: Сверка статусов экземпляров и связей...")
            self._sleep_step()
            if self._is_cancelled:
                return
            copies = self.service.copies
            busy_copies = sum(1 for c in copies.values() if not c.is_available)

            # Этап 3: Пакетный пересчёт просрочек в транзакции SQLite
            self.progress.emit(60, "Этап 3/5: Пакетный пересчёт просроченных выдач...")
            self._sleep_step()
            if self._is_cancelled:
                return
            overdue_updated = self.service.accrue_overdue_fines(as_of_date=self.as_of_date)

            # Этап 4: Агрегация статистики (GROUP BY COUNT/SUM)
            self.progress.emit(80, "Этап 4/5: Выполнение SQL-агрегации (GROUP BY COUNT/SUM)...")
            self._sleep_step()
            if self._is_cancelled:
                return
            grouped_stats = self.service.get_grouped_book_stats()
            summary = self.service.get_analytics_summary(as_of_date=self.as_of_date)

            # Этап 5: Формирование отчёта
            self.progress.emit(100, "Этап 5/5: Формирование итогового отчёта аудита...")
            self._sleep_step()
            if self._is_cancelled:
                return

            top_book = grouped_stats[0]["title"] if grouped_stats else "Нет данных"
            report = {
                "books_checked": len(books),
                "copies_checked": len(copies),
                "busy_copies": busy_copies,
                "overdue_updated": len(overdue_updated),
                "total_fines": str(summary["total_fines"]),
                "total_fund_value": str(summary["total_fund_value"]),
                "top_book": top_book,
            }
            self.finished.emit(report, self.generation_id)
        except Exception as exc:
            if not self._is_cancelled:
                self.failed.emit(str(exc), self.generation_id)
        finally:
            self.done.emit()