from datetime import datetime
from PyQt5.QtCore import QThread
from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QLabel,
    QComboBox,
    QLineEdit,
    QPushButton,
    QProgressBar,
    QTextEdit,
    QMessageBox,
)
from exceptions.domain_errors import LibraryError
from services.api_client import LocalCatalogTestServer
from services.services import LibraryService
from ui.workers import CatalogSyncWorker, LocalAuditWorker


class BackgroundTasksDialog(QDialog):
    """Окно фоновых операций (QThread): синхронизация HTTP API и локальный аудит."""

    def __init__(self, service: LibraryService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("Фоновые операции и HTTP API (QThread — ПР №10)")
        self.setMinimumSize(760, 560)

        # Запускаем встроенный локальный тестовый HTTP-сервер
        self.local_server = LocalCatalogTestServer()
        try:
            self.local_server.start()
        except OSError:
            pass

        # Управление жизненным циклом потоков и защитой от устаревших результатов
        self._sync_thread: QThread | None = None
        self._sync_worker: CatalogSyncWorker | None = None
        self._sync_generation: int = 0
        self._sync_cancelled: bool = False
        self._last_sync_url: str = ""

        self._audit_thread: QThread | None = None
        self._audit_worker: LocalAuditWorker | None = None
        self._audit_generation: int = 0
        self._audit_cancelled: bool = False

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # --- Блок 1: Фоновая HTTP-синхронизация каталога ---
        api_group = QGroupBox("1. Фоновая синхронизация каталога по HTTP (REST API)")
        api_layout = QVBoxLayout(api_group)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Тестовый сценарий API:"))
        self.preset_combo = QComboBox()
        base = self.local_server.base_url
        self.preset_combo.addItem("Успешная загрузка каталога (200 OK)", f"{base}/api/catalog")
        self.preset_combo.addItem("Медленный сервер (задержка 5.5 сек — проверка отзывчивости)", f"{base}/api/catalog/slow")
        self.preset_combo.addItem("Ошибка сервера (HTTP 500 Internal Server Error)", f"{base}/api/catalog/error")
        self.preset_combo.addItem("Некорректный JSON (ошибка парсинга)", f"{base}/api/catalog/bad-json")
        self.preset_combo.addItem("Отсутствие обязательных полей (ошибка валидации)", f"{base}/api/catalog/missing-fields")
        self.preset_combo.addItem("Несуществующий порт (сетевая ошибка)", "http://127.0.0.1:9999/api/catalog")
        preset_row.addWidget(self.preset_combo, 1)
        api_layout.addLayout(preset_row)

        url_row = QHBoxLayout()
        url_row.addWidget(QLabel("URL запроса:"))
        self.url_edit = QLineEdit(self.preset_combo.currentData())
        url_row.addWidget(self.url_edit, 1)
        api_layout.addLayout(url_row)

        self.sync_progress = QProgressBar()
        self.sync_progress.setRange(0, 100)
        self.sync_progress.setValue(0)
        api_layout.addWidget(self.sync_progress)

        self.sync_status_label = QLabel("Статус: Ожидание запуска.")
        api_layout.addWidget(self.sync_status_label)

        sync_btns = QHBoxLayout()
        self.sync_start_btn = QPushButton("Запустить синхронизацию")
        self.sync_cancel_btn = QPushButton("Отменить")
        self.sync_retry_btn = QPushButton("Повторить запрос")
        self.sync_cancel_btn.setEnabled(False)
        self.sync_retry_btn.setEnabled(False)
        sync_btns.addWidget(self.sync_start_btn)
        sync_btns.addWidget(self.sync_cancel_btn)
        sync_btns.addWidget(self.sync_retry_btn)
        api_layout.addLayout(sync_btns)

        self.sync_result_box = QTextEdit()
        self.sync_result_box.setReadOnly(True)
        self.sync_result_box.setMaximumHeight(95)
        self.sync_result_box.setPlaceholderText("Здесь отобразится последний успешный результат синхронизации...")
        api_layout.addWidget(self.sync_result_box)

        layout.addWidget(api_group)

        # --- Блок 2: Фоновая локальная обработка и аудит данных ---
        audit_group = QGroupBox("2. Фоновый аудит локальных данных и пересчёт просрочек (SQLite)")
        audit_layout = QVBoxLayout(audit_group)

        self.audit_progress = QProgressBar()
        self.audit_progress.setRange(0, 100)
        self.audit_progress.setValue(0)
        audit_layout.addWidget(self.audit_progress)

        self.audit_status_label = QLabel("Статус: Ожидание запуска.")
        audit_layout.addWidget(self.audit_status_label)

        audit_btns = QHBoxLayout()
        self.audit_start_btn = QPushButton("Запустить полный аудит фонда")
        self.audit_cancel_btn = QPushButton("Отменить аудит")
        self.audit_retry_btn = QPushButton("Повторить аудит")
        self.audit_cancel_btn.setEnabled(False)
        self.audit_retry_btn.setEnabled(False)
        audit_btns.addWidget(self.audit_start_btn)
        audit_btns.addWidget(self.audit_cancel_btn)
        audit_btns.addWidget(self.audit_retry_btn)
        audit_layout.addLayout(audit_btns)

        self.audit_result_box = QTextEdit()
        self.audit_result_box.setReadOnly(True)
        self.audit_result_box.setMaximumHeight(95)
        self.audit_result_box.setPlaceholderText("Здесь отобразится последний успешный отчёт локального аудита...")
        audit_layout.addWidget(self.audit_result_box)

        layout.addWidget(audit_group)

        close_btn = QPushButton("Закрыть окно")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)

        # Связывание сигналов и слотов
        self.preset_combo.currentIndexChanged.connect(
            lambda: self.url_edit.setText(self.preset_combo.currentData())
        )
        self.sync_start_btn.clicked.connect(self._start_sync)
        self.sync_cancel_btn.clicked.connect(self._cancel_sync)
        self.sync_retry_btn.clicked.connect(self._retry_sync)

        self.audit_start_btn.clicked.connect(self._start_audit)
        self.audit_cancel_btn.clicked.connect(self._cancel_audit)
        self.audit_retry_btn.clicked.connect(self._retry_audit)

    # --- Логика управления потоком HTTP-синхронизации ---

    def _start_sync(self) -> None:
        if self._sync_thread is not None and self._sync_thread.isRunning():
            QMessageBox.information(self, "Задача уже выполняется", "Дождитесь завершения или отмените текущий запрос.")
            return

        url = self.url_edit.text().strip()
        self._last_sync_url = url
        self._sync_generation += 1
        self._sync_cancelled = False
        current_gen = self._sync_generation

        self.sync_start_btn.setEnabled(False)
        self.sync_retry_btn.setEnabled(False)
        self.sync_cancel_btn.setEnabled(True)
        self.sync_progress.setValue(0)
        self.sync_status_label.setText("Статус: Запуск фонового потока...")

        thread = QThread(self)
        worker = CatalogSyncWorker(url=url, generation_id=current_gen, timeout=(3.0, 8.0))
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_sync_progress)
        worker.finished.connect(self._on_sync_finished)
        worker.failed.connect(self._on_sync_failed)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_sync_thread_cleaned)

        self._sync_thread = thread
        self._sync_worker = worker
        thread.start()

    def _cancel_sync(self) -> None:
        self._sync_cancelled = True
        self._sync_generation += 1
        if self._sync_worker is not None:
            self._sync_worker.cancel()
        self.sync_cancel_btn.setEnabled(False)
        self.sync_start_btn.setEnabled(True)
        self.sync_retry_btn.setEnabled(bool(self._last_sync_url))
        self.sync_status_label.setText("Статус: Запрос отменён пользователем (поздний ответ будет проигнорирован).")

    def _retry_sync(self) -> None:
        if self._last_sync_url:
            self.url_edit.setText(self._last_sync_url)
        self._start_sync()

    def _on_sync_progress(self, percent: int, message: str) -> None:
        if self._sync_cancelled:
            return
        self.sync_progress.setValue(percent)
        self.sync_status_label.setText(f"Статус: {message}")

    def _on_sync_finished(self, payload: dict, generation_id: int) -> None:
        # Защита от применения устаревшего или отменённого результата
        if self._sync_cancelled or generation_id != self._sync_generation:
            return

        try:
            stats = self.service.apply_external_catalog(payload)
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.sync_status_label.setText("Статус: Синхронизация успешно завершена и сохранена в SQLite.")
            self.sync_result_box.setPlainText(
                f"[{timestamp}] Источник: {payload['source']} (версия {payload['catalog_version']})\n"
                f"Добавлено новых книг: {stats['books_added']} | Обновлено книг: {stats['books_updated']} | "
                f"Добавлено экземпляров: {stats['copies_added']}"
            )
            QMessageBox.information(
                self,
                "Синхронизация завершена",
                f"Каталог обновлён в транзакции SQLite:\n"
                f"Новых книг: {stats['books_added']}, обновлено: {stats['books_updated']}, "
                f"экземпляров: {stats['copies_added']}.",
            )
        except LibraryError as exc:
            self.sync_status_label.setText(f"Статус: Ошибка записи в БД — {exc}")
            QMessageBox.warning(self, "Ошибка транзакции", str(exc))

    def _on_sync_failed(self, error_msg: str, generation_id: int) -> None:
        if self._sync_cancelled or generation_id != self._sync_generation:
            return
        self.sync_progress.setValue(0)
        self.sync_status_label.setText(f"Статус: Ошибка — {error_msg}")
        QMessageBox.warning(self, "Ошибка HTTP-синхронизации", error_msg)

    def _on_sync_thread_cleaned(self) -> None:
        self._sync_thread = None
        self._sync_worker = None
        self.sync_start_btn.setEnabled(True)
        self.sync_cancel_btn.setEnabled(False)
        self.sync_retry_btn.setEnabled(bool(self._last_sync_url))

    # --- Логика управления потоком локального аудита ---

    def _start_audit(self) -> None:
        if self._audit_thread is not None and self._audit_thread.isRunning():
            QMessageBox.information(self, "Задача уже выполняется", "Локальный аудит уже запущен.")
            return

        self._audit_generation += 1
        self._audit_cancelled = False
        current_gen = self._audit_generation

        self.audit_start_btn.setEnabled(False)
        self.audit_retry_btn.setEnabled(False)
        self.audit_cancel_btn.setEnabled(True)
        self.audit_progress.setValue(0)
        self.audit_status_label.setText("Статус: Подготовка локального аудита...")

        thread = QThread(self)
        worker = LocalAuditWorker(service=self.service, generation_id=current_gen, step_delay=0.45)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_audit_progress)
        worker.finished.connect(self._on_audit_finished)
        worker.failed.connect(self._on_audit_failed)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_audit_thread_cleaned)

        self._audit_thread = thread
        self._audit_worker = worker
        thread.start()

    def _cancel_audit(self) -> None:
        self._audit_cancelled = True
        self._audit_generation += 1
        if self._audit_worker is not None:
            self._audit_worker.cancel()
        self.audit_cancel_btn.setEnabled(False)
        self.audit_start_btn.setEnabled(True)
        self.audit_retry_btn.setEnabled(True)
        self.audit_status_label.setText("Статус: Аудит отменён пользователем.")

    def _retry_audit(self) -> None:
        self._start_audit()

    def _on_audit_progress(self, percent: int, message: str) -> None:
        if self._audit_cancelled:
            return
        self.audit_progress.setValue(percent)
        self.audit_status_label.setText(f"Статус: {message}")

    def _on_audit_finished(self, report: dict, generation_id: int) -> None:
        if self._audit_cancelled or generation_id != self._audit_generation:
            return

        try:
            self.service.finalize_local_audit(report)
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.audit_status_label.setText("Статус: Локальный аудит завершён.")
            self.audit_result_box.setPlainText(
                f"[{timestamp}] Итоги аудита:\n"
                f"Проверено книг: {report['books_checked']} | Экземпляров: {report['copies_checked']} "
                f"(на руках: {report['busy_copies']})\n"
                f"Обновлено просроченных выдач: {report['overdue_updated']} | "
                f"Сумма штрафов: {report['total_fines']} тг | Самая популярная книга: «{report['top_book']}»"
            )
        except LibraryError as exc:
            self.audit_status_label.setText(f"Статус: Ошибка сохранения отчёта — {exc}")

    def _on_audit_failed(self, error_msg: str, generation_id: int) -> None:
        if self._audit_cancelled or generation_id != self._audit_generation:
            return
        self.audit_progress.setValue(0)
        self.audit_status_label.setText(f"Статус: Ошибка аудита — {error_msg}")
        QMessageBox.warning(self, "Ошибка локального аудита", error_msg)

    def _on_audit_thread_cleaned(self) -> None:
        self._audit_thread = None
        self._audit_worker = None
        self.audit_start_btn.setEnabled(True)
        self.audit_cancel_btn.setEnabled(False)
        self.audit_retry_btn.setEnabled(True)

    def closeEvent(self, event) -> None:
        # При закрытии окна помечаем задачи отменёнными, чтобы поздние сигналы не применялись
        self._sync_cancelled = True
        self._sync_generation += 1
        if self._sync_worker is not None:
            self._sync_worker.cancel()

        self._audit_cancelled = True
        self._audit_generation += 1
        if self._audit_worker is not None:
            self._audit_worker.cancel()

        self.local_server.stop()
        super().closeEvent(event)