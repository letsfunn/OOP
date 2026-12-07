from datetime import date
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QPushButton,
    QLineEdit,
    QComboBox,
    QCheckBox,
    QLabel,
    QAction,
    QMessageBox,
    QDialog,
    QDialogButtonBox,
    QSpinBox,
    QTextEdit,
    QInputDialog,
)

from models.books import Book, PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader
from models.factory import BookFactory
from models.strategies import FINE_STRATEGIES
from services.services import LibraryService
from ui.report_window import ReportWindow
from ui.background_dialog import BackgroundTasksDialog


class _BookFormDialog(QDialog):
    """Диалог добавления и редактирования издания с созданием через BookFactory."""

    def __init__(self, book: Book | None = None, parent=None):
        super().__init__(parent)
        self.editing_book = book
        self.setWindowTitle("Редактировать книгу" if book else "Добавить книгу")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit(book.entity_id if book else "")
        self.id_edit.setPlaceholderText("Например: B-001")
        if book is not None:
            self.id_edit.setEnabled(False)

        self.type_combo = QComboBox()
        self.type_combo.addItem("Печатная книга (PrintedBook)", "PrintedBook")
        self.type_combo.addItem("Электронная книга (EBook)", "EBook")
        self.type_combo.addItem("Аудиокнига (AudioBook)", "AudioBook")
        if book is not None:
            idx = self.type_combo.findData(book.__class__.__name__)
            if idx >= 0:
                self.type_combo.setCurrentIndex(idx)
            self.type_combo.setEnabled(False)

        self.title_edit = QLineEdit(book.title if book else "")
        self.author_edit = QLineEdit(book.author if book else "")

        self.year_spin = QSpinBox()
        self.year_spin.setRange(1, 2100)
        self.year_spin.setValue(book.year if book else 2024)

        self.pages_spin = QSpinBox()
        self.pages_spin.setRange(1, 50000)
        self.pages_spin.setValue(book.pages if book else 300)

        self.price_edit = QLineEdit(str(book.price) if book else "2500.00")

        self.extra_label = QLabel("Тип переплёта:")
        self.extra_edit = QLineEdit()
        if isinstance(book, PrintedBook):
            self.extra_edit.setText(book.cover_type)
        elif isinstance(book, EBook):
            self.extra_edit.setText(book.file_format)
        elif isinstance(book, AudioBook):
            self.extra_edit.setText(str(book.duration_hours))

        form.addRow("ID книги:", self.id_edit)
        form.addRow("Тип издания:", self.type_combo)
        form.addRow("Название:", self.title_edit)
        form.addRow("Автор:", self.author_edit)
        form.addRow("Год издания:", self.year_spin)
        form.addRow("Страниц:", self.pages_spin)
        form.addRow("Цена (тенге):", self.price_edit)
        form.addRow(self.extra_label, self.extra_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.type_combo.currentIndexChanged.connect(self._update_extra_hint)
        self._update_extra_hint()

    def _update_extra_hint(self) -> None:
        b_type = self.type_combo.currentData()
        if b_type == "PrintedBook":
            self.extra_label.setText("Тип переплёта:")
            self.extra_edit.setPlaceholderText("Твердый / Мягкий")
        elif b_type == "EBook":
            self.extra_label.setText("Формат файла:")
            self.extra_edit.setPlaceholderText("PDF / EPUB / FB2")
        else:
            self.extra_label.setText("Длительность (часов):")
            self.extra_edit.setPlaceholderText("Например: 10.5")

    def build_book(self) -> Book:
        raw_extra = self.extra_edit.text().strip()
        extra_val: str | float | None = raw_extra if raw_extra else None
        return BookFactory.create_book(
            book_type=self.type_combo.currentData(),
            entity_id=self.id_edit.text().strip(),
            title=self.title_edit.text().strip(),
            author=self.author_edit.text().strip(),
            year=self.year_spin.value(),
            pages=self.pages_spin.value(),
            price=self.price_edit.text().strip(),
            extra=extra_val,
        )

    def get_update_payload(self) -> dict:
        raw_extra = self.extra_edit.text().strip()
        return {
            "title": self.title_edit.text().strip(),
            "author": self.author_edit.text().strip(),
            "year": self.year_spin.value(),
            "pages": self.pages_spin.value(),
            "price": self.price_edit.text().strip(),
            "extra_attr": raw_extra if raw_extra else None,
        }


class _CopyFormDialog(QDialog):
    """Диалог добавления и редактирования экземпляра книги."""

    def __init__(
        self,
        books: list[Book],
        copy_obj: BookCopy | None = None,
        default_book_id: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.editing_copy = copy_obj
        self.setWindowTitle("Редактировать экземпляр" if copy_obj else "Добавить экземпляр")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit(copy_obj.entity_id if copy_obj else "")
        self.id_edit.setPlaceholderText("Например: C-001")
        if copy_obj is not None:
            self.id_edit.setEnabled(False)

        self.book_combo = QComboBox()
        for b in books:
            self.book_combo.addItem(f"{b.entity_id} — {b.title}", b.entity_id)
        target_book = copy_obj.book_id if copy_obj else default_book_id
        if target_book:
            idx = self.book_combo.findData(target_book)
            if idx >= 0:
                self.book_combo.setCurrentIndex(idx)
        if copy_obj is not None:
            self.book_combo.setEnabled(False)

        self.inv_edit = QLineEdit(copy_obj.inventory_number if copy_obj else "")
        self.inv_edit.setPlaceholderText("Например: INV-1001")

        self.cond_combo = QComboBox()
        self.cond_combo.setEditable(True)
        self.cond_combo.addItems(["Отличное", "Хорошее", "Удовлетворительное", "Требует ремонта"])
        if copy_obj is not None:
            self.cond_combo.setCurrentText(copy_obj.condition)

        form.addRow("ID экземпляра:", self.id_edit)
        form.addRow("Книга:", self.book_combo)
        form.addRow("Инвентарный №:", self.inv_edit)
        form.addRow("Состояние:", self.cond_combo)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def build_copy(self) -> BookCopy:
        return BookCopy(
            entity_id=self.id_edit.text().strip(),
            book_id=self.book_combo.currentData(),
            inventory_number=self.inv_edit.text().strip(),
            condition=self.cond_combo.currentText().strip() or "Хорошее",
        )


class _ReaderFormDialog(QDialog):
    """Диалог регистрации и редактирования читателя."""

    def __init__(self, reader: Reader | None = None, parent=None):
        super().__init__(parent)
        self.editing_reader = reader
        self.setWindowTitle("Редактировать читателя" if reader else "Зарегистрировать читателя")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit(reader.entity_id if reader else "")
        self.id_edit.setPlaceholderText("Например: R-001")
        if reader is not None:
            self.id_edit.setEnabled(False)

        self.name_edit = QLineEdit(reader.name if reader else "")
        self.name_edit.setPlaceholderText("Иванов Иван Иванович")

        self.email_edit = QLineEdit(reader.email if reader else "")
        self.email_edit.setPlaceholderText("reader@example.com")

        form.addRow("ID читателя:", self.id_edit)
        form.addRow("ФИО:", self.name_edit)
        form.addRow("Email:", self.email_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def build_reader(self) -> Reader:
        return Reader(
            entity_id=self.id_edit.text().strip(),
            name=self.name_edit.text().strip(),
            email=self.email_edit.text().strip(),
        )


class _IssueLoanDialog(QDialog):
    """Диалог оформления выдачи экземпляра читателю."""

    def __init__(
        self,
        readers: list[Reader],
        copies: list[BookCopy],
        books_map: dict[str, Book],
        preselected_copy_id: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Оформить выдачу книги")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.reader_combo = QComboBox()
        for r in readers:
            self.reader_combo.addItem(f"{r.entity_id} — {r.name} ({r.email})", r.entity_id)

        self.copy_combo = QComboBox()
        for c in copies:
            title = books_map[c.book_id].title if c.book_id in books_map else c.book_id
            status_tag = "свободен" if c.is_available else "занят"
            self.copy_combo.addItem(
                f"{c.entity_id} [{c.inventory_number}] — {title} ({status_tag})",
                c.entity_id,
            )

        if preselected_copy_id:
            idx = self.copy_combo.findData(preselected_copy_id)
            if idx >= 0:
                self.copy_combo.setCurrentIndex(idx)

        form.addRow("Читатель:", self.reader_combo)
        form.addRow("Экземпляр:", self.copy_combo)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class _EntityDetailDialog(QDialog):
    """Окно просмотра подробной карточки сущности и её локальной истории."""

    def __init__(self, title: str, summary: str, history: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(540, 360)

        layout = QVBoxLayout(self)
        info_label = QLabel(summary)
        info_label.setWordWrap(True)
        info_label.setStyleSheet("padding: 8px; background: #f3f6fa; border-radius: 4px;")
        layout.addWidget(info_label)

        layout.addWidget(QLabel("История изменений сущности:"))
        history_edit = QTextEdit()
        history_edit.setReadOnly(True)
        history_edit.setPlainText("\n".join(history) if history else "Записи в истории отсутствуют.")
        layout.addWidget(history_edit)

        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)


class MainWindow(QMainWindow):
    """Главное окно информационной системы библиотеки (PyQt5 + SQLite + ORM + QThread)."""

    def __init__(self, service: LibraryService):
        super().__init__()
        self.service = service
        self.setWindowTitle("Информационная система библиотеки (PyQt5 + SQLite + ORM + QThread)")
        self.setMinimumSize(1100, 680)

        self._build_menu_and_toolbar()
        self._build_tabs()
        self.refresh_all()

    def _build_menu_and_toolbar(self) -> None:
        toolbar = self.addToolBar("Основные действия")
        toolbar.setMovable(False)

        act_issue = QAction("Выдать книгу", self)
        act_issue.triggered.connect(self._on_issue_loan)

        act_report = QAction("Аналитика и ORM-отчёт", self)
        act_report.triggered.connect(self._on_open_report)

        act_bg = QAction("Фоновые задачи и API", self)
        act_bg.triggered.connect(self._on_open_background_tasks)

        act_import = QAction("Импорт из JSON в SQLite", self)
        act_import.triggered.connect(self._on_import_json)

        act_export = QAction("Экспорт в JSON + Backup", self)
        act_export.triggered.connect(self._on_manual_save)

        toolbar.addAction(act_issue)
        toolbar.addAction(act_report)
        toolbar.addAction(act_bg)
        toolbar.addAction(act_import)
        toolbar.addAction(act_export)

        toolbar.addSeparator()
        toolbar.addWidget(QLabel(" Тариф штрафов: "))
        self.strategy_combo = QComboBox()
        for key, strategy in FINE_STRATEGIES.items():
            self.strategy_combo.addItem(strategy.display_name, key)
        self.strategy_combo.currentIndexChanged.connect(self._on_strategy_changed)
        toolbar.addWidget(self.strategy_combo)

        menu = self.menuBar()
        file_menu = menu.addMenu("Файл")
        file_menu.addAction(act_import)
        file_menu.addAction(act_export)
        act_exit = QAction("Выход", self)
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        ops_menu = menu.addMenu("Операции")
        ops_menu.addAction(act_issue)
        ops_menu.addAction(act_report)
        ops_menu.addAction(act_bg)

    def _build_tabs(self) -> None:
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        # --- Вкладка 1: Каталог книг ---
        books_tab = QWidget()
        books_layout = QVBoxLayout(books_tab)

        filter_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по ID, названию или автору...")

        self.type_combo = QComboBox()
        self.type_combo.addItem("Все типы", "ALL")
        self.type_combo.addItem("Печатные (PrintedBook)", "PrintedBook")
        self.type_combo.addItem("Электронные (EBook)", "EBook")
        self.type_combo.addItem("Аудиокниги (AudioBook)", "AudioBook")

        self.avail_combo = QComboBox()
        self.avail_combo.addItem("Все статусы", "ALL")
        self.avail_combo.addItem("Есть свободные", "AVAILABLE")
        self.avail_combo.addItem("Нет свободных", "UNAVAILABLE")

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Сортировка: Год", "year")
        self.sort_combo.addItem("Сортировка: Цена", "price")
        self.sort_combo.addItem("Сортировка: Название", "title")

        self.reverse_check = QCheckBox("По убыванию")
        reset_btn = QPushButton("Сбросить")

        filter_row.addWidget(self.search_edit, 2)
        filter_row.addWidget(self.type_combo)
        filter_row.addWidget(self.avail_combo)
        filter_row.addWidget(self.sort_combo)
        filter_row.addWidget(self.reverse_check)
        filter_row.addWidget(reset_btn)
        books_layout.addLayout(filter_row)

        book_btns = QHBoxLayout()
        add_book_btn = QPushButton("Добавить книгу")
        edit_book_btn = QPushButton("Редактировать")
        del_book_btn = QPushButton("Удалить")
        add_copy_btn = QPushButton("Добавить экземпляр")
        detail_book_btn = QPushButton("Подробнее и история")
        book_btns.addWidget(add_book_btn)
        book_btns.addWidget(edit_book_btn)
        book_btns.addWidget(del_book_btn)
        book_btns.addWidget(add_copy_btn)
        book_btns.addWidget(detail_book_btn)
        book_btns.addStretch()
        books_layout.addLayout(book_btns)

        self.books_table = QTableWidget(0, 8)
        self.books_table.setHorizontalHeaderLabels(
            ["ID", "Тип", "Название", "Автор", "Год", "Стр.", "Цена (тг)", "Свободно / Всего"]
        )
        self.books_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.books_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.books_table.setEditTriggers(QTableWidget.NoEditTriggers)
        books_layout.addWidget(self.books_table)

        self.search_edit.textChanged.connect(self._refresh_books_table)
        self.type_combo.currentIndexChanged.connect(self._refresh_books_table)
        self.avail_combo.currentIndexChanged.connect(self._refresh_books_table)
        self.sort_combo.currentIndexChanged.connect(self._refresh_books_table)
        self.reverse_check.stateChanged.connect(self._refresh_books_table)
        reset_btn.clicked.connect(self._reset_book_filters)

        add_book_btn.clicked.connect(self._on_add_book)
        edit_book_btn.clicked.connect(self._on_edit_book)
        del_book_btn.clicked.connect(self._on_delete_book)
        add_copy_btn.clicked.connect(self._on_add_copy_for_selected_book)
        detail_book_btn.clicked.connect(self._on_book_details)

        self.tabs.addTab(books_tab, "Каталог книг")

        # --- Вкладка 2: Экземпляры и выдачи ---
        ops_tab = QWidget()
        ops_layout = QVBoxLayout(ops_tab)

        ops_layout.addWidget(QLabel("<b>Экземпляры библиотечного фонда:</b>"))
        copy_btns = QHBoxLayout()
        new_copy_btn = QPushButton("Добавить экземпляр")
        edit_copy_btn = QPushButton("Редактировать экземпляр")
        del_copy_btn = QPushButton("Удалить экземпляр")
        issue_sel_btn = QPushButton("Выдать выбранный экземпляр")
        copy_hist_btn = QPushButton("История экземпляра")
        copy_btns.addWidget(new_copy_btn)
        copy_btns.addWidget(edit_copy_btn)
        copy_btns.addWidget(del_copy_btn)
        copy_btns.addWidget(issue_sel_btn)
        copy_btns.addWidget(copy_hist_btn)
        copy_btns.addStretch()
        ops_layout.addLayout(copy_btns)

        self.copies_table = QTableWidget(0, 6)
        self.copies_table.setHorizontalHeaderLabels(
            ["ID экз.", "ID книги", "Название книги", "Инв. №", "Состояние", "Статус"]
        )
        self.copies_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.copies_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.copies_table.setEditTriggers(QTableWidget.NoEditTriggers)
        ops_layout.addWidget(self.copies_table)

        ops_layout.addWidget(QLabel("<b>Журнал выдач читателям:</b>"))
        loan_btns = QHBoxLayout()
        issue_loan_btn = QPushButton("Оформить выдачу")
        extend_loan_btn = QPushButton("Продлить срок")
        return_loan_btn = QPushButton("Принять возврат")
        loan_hist_btn = QPushButton("История выдачи")
        loan_btns.addWidget(issue_loan_btn)
        loan_btns.addWidget(extend_loan_btn)
        loan_btns.addWidget(return_loan_btn)
        loan_btns.addWidget(loan_hist_btn)
        loan_btns.addStretch()
        ops_layout.addLayout(loan_btns)

        self.loans_table = QTableWidget(0, 8)
        self.loans_table.setHorizontalHeaderLabels(
            [
                "ID выдачи",
                "Читатель",
                "Книга",
                "Экземпляр",
                "Дата выдачи",
                "Срок возврата",
                "Продлений",
                "Статус / Штраф",
            ]
        )
        self.loans_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.loans_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.loans_table.setEditTriggers(QTableWidget.NoEditTriggers)
        ops_layout.addWidget(self.loans_table)

        new_copy_btn.clicked.connect(self._on_add_copy)
        edit_copy_btn.clicked.connect(self._on_edit_copy)
        del_copy_btn.clicked.connect(self._on_delete_copy)
        issue_sel_btn.clicked.connect(self._on_issue_selected_copy)
        copy_hist_btn.clicked.connect(self._on_copy_details)

        issue_loan_btn.clicked.connect(self._on_issue_loan)
        extend_loan_btn.clicked.connect(self._on_extend_loan)
        return_loan_btn.clicked.connect(self._on_return_loan)
        loan_hist_btn.clicked.connect(self._on_loan_details)

        self.tabs.addTab(ops_tab, "Экземпляры и выдачи")

        # --- Вкладка 3: Читатели ---
        readers_tab = QWidget()
        readers_layout = QVBoxLayout(readers_tab)

        reader_btns = QHBoxLayout()
        add_reader_btn = QPushButton("Зарегистрировать читателя")
        edit_reader_btn = QPushButton("Редактировать читателя")
        del_reader_btn = QPushButton("Удалить читателя")
        reader_hist_btn = QPushButton("История читателя")
        reader_btns.addWidget(add_reader_btn)
        reader_btns.addWidget(edit_reader_btn)
        reader_btns.addWidget(del_reader_btn)
        reader_btns.addWidget(reader_hist_btn)
        reader_btns.addStretch()
        readers_layout.addLayout(reader_btns)

        self.readers_table = QTableWidget(0, 5)
        self.readers_table.setHorizontalHeaderLabels(
            ["ID читателя", "ФИО", "Email", "Активных книг", "Записей в истории"]
        )
        self.readers_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.readers_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.readers_table.setEditTriggers(QTableWidget.NoEditTriggers)
        readers_layout.addWidget(self.readers_table)

        add_reader_btn.clicked.connect(self._on_add_reader)
        edit_reader_btn.clicked.connect(self._on_edit_reader)
        del_reader_btn.clicked.connect(self._on_delete_reader)
        reader_hist_btn.clicked.connect(self._on_reader_details)

        self.tabs.addTab(readers_tab, "Читатели")

        # --- Вкладка 4: Очередь бронирования (экзаменационная доработка) ---
        res_tab = QWidget()
        res_layout = QVBoxLayout(res_tab)

        res_btns = QHBoxLayout()
        add_res_btn = QPushButton("Забронировать книгу в очередь")
        cancel_res_btn = QPushButton("Отменить выбранную бронь")
        res_btns.addWidget(add_res_btn)
        res_btns.addWidget(cancel_res_btn)
        res_btns.addStretch()
        res_layout.addLayout(res_btns)

        self.reservations_table = QTableWidget(0, 6)
        self.reservations_table.setHorizontalHeaderLabels(
            ["ID брони", "Книга", "Читатель", "Дата заявки", "Статус", "Закреплённый экземпляр"]
        )
        self.reservations_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.reservations_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.reservations_table.setEditTriggers(QTableWidget.NoEditTriggers)
        res_layout.addWidget(self.reservations_table)

        add_res_btn.clicked.connect(self._on_create_reservation)
        cancel_res_btn.clicked.connect(self._on_cancel_reservation)

        self.tabs.addTab(res_tab, "Очередь бронирования")

    # --- Обновление таблиц ---

    def refresh_all(self) -> None:
        self._refresh_books_table()
        self._refresh_copies_table()
        self._refresh_loans_table()
        self._refresh_readers_table()
        self._refresh_reservations_table()

        books_cnt = len(self.service.books)
        copies = list(self.service.copies.values())
        free_cnt = sum(1 for c in copies if c.is_available)
        active_loans = sum(1 for ln in self.service.loans.values() if not ln.returned)
        active_res = sum(1 for r in self.service.reservations.values() if r.status == "ACTIVE")
        self.statusBar().showMessage(
            f"SQLite: Книг: {books_cnt} | Экземпляров: {len(copies)} (свободно: {free_cnt}) | "
            f"Активных выдач: {active_loans} | Активных броней: {active_res}"
        )

    def _reset_book_filters(self) -> None:
        self.search_edit.clear()
        self.type_combo.setCurrentIndex(0)
        self.avail_combo.setCurrentIndex(0)
        self.sort_combo.setCurrentIndex(0)
        self.reverse_check.setChecked(False)
        self._refresh_books_table()

    def _refresh_books_table(self) -> None:
        books = self.service.query_books(
            search_query=self.search_edit.text(),
            book_type=self.type_combo.currentData(),
            availability=self.avail_combo.currentData(),
            sort_by=self.sort_combo.currentData(),
            reverse=self.reverse_check.isChecked(),
        )
        all_copies = list(self.service.copies.values())

        self.books_table.setRowCount(len(books))
        for row, book in enumerate(books):
            b_copies = [c for c in all_copies if c.book_id == book.entity_id]
            free_c = sum(1 for c in b_copies if c.is_available)
            self.books_table.setItem(row, 0, QTableWidgetItem(book.entity_id))
            self.books_table.setItem(row, 1, QTableWidgetItem(book.__class__.__name__))
            self.books_table.setItem(row, 2, QTableWidgetItem(book.title))
            self.books_table.setItem(row, 3, QTableWidgetItem(book.author))
            self.books_table.setItem(row, 4, QTableWidgetItem(str(book.year)))
            self.books_table.setItem(row, 5, QTableWidgetItem(str(book.pages)))
            self.books_table.setItem(row, 6, QTableWidgetItem(str(book.price)))
            self.books_table.setItem(row, 7, QTableWidgetItem(f"{free_c} / {len(b_copies)}"))

    def _refresh_copies_table(self) -> None:
        copies = list(self.service.copies.values())
        books_map = self.service.books
        reserved_map = {
            r.assigned_copy_id: r.reader_id
            for r in self.service.reservations.values()
            if r.status == "ACTIVE" and r.assigned_copy_id
        }

        self.copies_table.setRowCount(len(copies))
        for row, copy_obj in enumerate(copies):
            book_title = (
                books_map[copy_obj.book_id].title
                if copy_obj.book_id in books_map
                else copy_obj.book_id
            )
            if not copy_obj.is_available:
                status_str = "Выдан читателю"
            elif copy_obj.entity_id in reserved_map:
                status_str = f"Зарезервирован ({reserved_map[copy_obj.entity_id]})"
            else:
                status_str = "Свободен"

            self.copies_table.setItem(row, 0, QTableWidgetItem(copy_obj.entity_id))
            self.copies_table.setItem(row, 1, QTableWidgetItem(copy_obj.book_id))
            self.copies_table.setItem(row, 2, QTableWidgetItem(book_title))
            self.copies_table.setItem(row, 3, QTableWidgetItem(copy_obj.inventory_number))
            self.copies_table.setItem(row, 4, QTableWidgetItem(copy_obj.condition))
            self.copies_table.setItem(row, 5, QTableWidgetItem(status_str))

    def _refresh_loans_table(self) -> None:
        loans = list(self.service.loans.values())
        books_map = self.service.books
        readers_map = self.service.readers
        today = date.today()

        self.loans_table.setRowCount(len(loans))
        for row, ln in enumerate(loans):
            reader_name = (
                readers_map[ln.reader_id].name if ln.reader_id in readers_map else ln.reader_id
            )
            book_title = books_map[ln.book_id].title if ln.book_id in books_map else ln.book_id

            if ln.returned:
                status_text = f"Возвращена (штраф: {ln.accrued_fine} тг)"
            elif today > ln.due_date:
                overdue_days = (today - ln.due_date).days
                status_text = f"Просрочена ({overdue_days} дн.)"
            else:
                status_text = "Активна"

            self.loans_table.setItem(row, 0, QTableWidgetItem(ln.entity_id))
            self.loans_table.setItem(row, 1, QTableWidgetItem(f"{ln.reader_id}: {reader_name}"))
            self.loans_table.setItem(row, 2, QTableWidgetItem(book_title))
            self.loans_table.setItem(row, 3, QTableWidgetItem(ln.copy_id))
            self.loans_table.setItem(
                row, 4, QTableWidgetItem(ln.issued_at.strftime("%Y-%m-%d %H:%M"))
            )
            self.loans_table.setItem(row, 5, QTableWidgetItem(ln.due_date.isoformat()))
            self.loans_table.setItem(row, 6, QTableWidgetItem(str(ln.extensions_count)))
            self.loans_table.setItem(row, 7, QTableWidgetItem(status_text))

    def _refresh_readers_table(self) -> None:
        readers = list(self.service.readers.values())
        self.readers_table.setRowCount(len(readers))
        for row, reader in enumerate(readers):
            self.readers_table.setItem(row, 0, QTableWidgetItem(reader.entity_id))
            self.readers_table.setItem(row, 1, QTableWidgetItem(reader.name))
            self.readers_table.setItem(row, 2, QTableWidgetItem(reader.email))
            self.readers_table.setItem(row, 3, QTableWidgetItem(str(len(reader.active_loan_ids))))
            self.readers_table.setItem(row, 4, QTableWidgetItem(str(len(reader.get_history()))))

    def _refresh_reservations_table(self) -> None:
        reservations = list(self.service.reservations.values())
        books_map = self.service.books
        readers_map = self.service.readers

        self.reservations_table.setRowCount(len(reservations))
        for row, res in enumerate(reservations):
            book_title = books_map[res.book_id].title if res.book_id in books_map else res.book_id
            reader_name = (
                readers_map[res.reader_id].name if res.reader_id in readers_map else res.reader_id
            )
            status_map = {
                "ACTIVE": "Активна (в очереди)",
                "FULFILLED": "Выполнена (выдана)",
                "CANCELLED": "Отменена",
            }
            copy_text = res.assigned_copy_id if res.assigned_copy_id else "Ожидает возврата"

            self.reservations_table.setItem(row, 0, QTableWidgetItem(res.entity_id))
            self.reservations_table.setItem(row, 1, QTableWidgetItem(f"{res.book_id}: {book_title}"))
            self.reservations_table.setItem(
                row, 2, QTableWidgetItem(f"{res.reader_id}: {reader_name}")
            )
            self.reservations_table.setItem(
                row, 3, QTableWidgetItem(res.created_at.strftime("%Y-%m-%d %H:%M"))
            )
            self.reservations_table.setItem(
                row, 4, QTableWidgetItem(status_map.get(res.status, res.status))
            )
            self.reservations_table.setItem(row, 5, QTableWidgetItem(copy_text))

    # --- CRUD по книгам ---

    def _selected_id(self, table: QTableWidget) -> str | None:
        row = table.currentRow()
        if row < 0:
            return None
        item = table.item(row, 0)
        return item.text() if item else None

    def _on_add_book(self) -> None:
        dlg = _BookFormDialog(parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        try:
            book = dlg.build_book()
            self.service.add_book(book)
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка добавления книги", str(exc))

    def _on_edit_book(self) -> None:
        book_id = self._selected_id(self.books_table)
        if not book_id:
            QMessageBox.information(self, "Выбор книги", "Выберите книгу в таблице.")
            return
        try:
            book = self.service.get_book(book_id)
            dlg = _BookFormDialog(book=book, parent=self)
            if dlg.exec_() != QDialog.Accepted:
                return
            self.service.update_book(book_id=book_id, **dlg.get_update_payload())
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка редактирования книги", str(exc))

    def _on_delete_book(self) -> None:
        book_id = self._selected_id(self.books_table)
        if not book_id:
            QMessageBox.information(self, "Выбор книги", "Выберите книгу для удаления.")
            return
        try:
            self.service.delete_book(book_id)
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Невозможно удалить книгу", str(exc))

    def _on_book_details(self) -> None:
        book_id = self._selected_id(self.books_table)
        if not book_id:
            QMessageBox.information(self, "Выбор книги", "Выберите книгу в таблице.")
            return
        try:
            book = self.service.get_book(book_id)
            summary = (
                f"{book.get_details()}\n"
                f"Срок выдачи: {book.get_loan_period()} дн. | "
                f"Базовый штраф за 1 день просрочки: {book.calculate_fine(1)} тенге"
            )
            dlg = _EntityDetailDialog(
                f"Карточка книги {book.entity_id}", summary, book.get_history(), parent=self
            )
            dlg.exec_()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    # --- CRUD по экземплярам ---

    def _on_add_copy_for_selected_book(self) -> None:
        book_id = self._selected_id(self.books_table)
        self._open_add_copy_dialog(default_book_id=book_id)

    def _on_add_copy(self) -> None:
        self._open_add_copy_dialog(default_book_id=None)

    def _open_add_copy_dialog(self, default_book_id: str | None) -> None:
        books = list(self.service.books.values())
        if not books:
            QMessageBox.warning(self, "Нет книг", "Сначала добавьте хотя бы одну книгу в каталог.")
            return
        dlg = _CopyFormDialog(books=books, default_book_id=default_book_id, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        try:
            copy_obj = dlg.build_copy()
            self.service.add_copy(copy_obj)
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка добавления экземпляра", str(exc))

    def _on_edit_copy(self) -> None:
        copy_id = self._selected_id(self.copies_table)
        if not copy_id:
            QMessageBox.information(self, "Выбор экземпляра", "Выберите экземпляр в таблице.")
            return
        try:
            copy_obj = self.service.get_copy(copy_id)
            books = list(self.service.books.values())
            dlg = _CopyFormDialog(books=books, copy_obj=copy_obj, parent=self)
            if dlg.exec_() != QDialog.Accepted:
                return
            self.service.update_copy(
                copy_id=copy_id,
                inventory_number=dlg.inv_edit.text().strip(),
                condition=dlg.cond_combo.currentText().strip(),
            )
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка редактирования экземпляра", str(exc))

    def _on_delete_copy(self) -> None:
        copy_id = self._selected_id(self.copies_table)
        if not copy_id:
            QMessageBox.information(self, "Выбор экземпляра", "Выберите экземпляр для удаления.")
            return
        try:
            self.service.delete_copy(copy_id)
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Невозможно удалить экземпляр", str(exc))

    def _on_copy_details(self) -> None:
        copy_id = self._selected_id(self.copies_table)
        if not copy_id:
            QMessageBox.information(self, "Выбор экземпляра", "Выберите экземпляр в таблице.")
            return
        try:
            copy_obj = self.service.get_copy(copy_id)
            dlg = _EntityDetailDialog(
                f"Экземпляр {copy_obj.entity_id}",
                copy_obj.get_summary(),
                copy_obj.get_history(),
                parent=self,
            )
            dlg.exec_()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    # --- Выдача, продление, возврат ---

    def _on_issue_selected_copy(self) -> None:
        copy_id = self._selected_id(self.copies_table)
        self._open_issue_dialog(preselected_copy_id=copy_id)

    def _on_issue_loan(self) -> None:
        self._open_issue_dialog(preselected_copy_id=None)

    def _open_issue_dialog(self, preselected_copy_id: str | None) -> None:
        readers = list(self.service.readers.values())
        copies = list(self.service.copies.values())
        if not readers or not copies:
            QMessageBox.warning(
                self, "Недостаточно данных", "Нужны зарегистрированные читатели и экземпляры книг."
            )
            return

        dlg = _IssueLoanDialog(
            readers=readers,
            copies=copies,
            books_map=self.service.books,
            preselected_copy_id=preselected_copy_id,
            parent=self,
        )
        if dlg.exec_() != QDialog.Accepted:
            return

        try:
            loan = self.service.issue_copy(
                reader_id=dlg.reader_combo.currentData(),
                copy_id=dlg.copy_combo.currentData(),
            )
            self.refresh_all()
            QMessageBox.information(
                self,
                "Выдача оформлена",
                f"Выдача {loan.entity_id} успешно создана.\nСрок возврата: {loan.due_date.isoformat()}",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка выдачи", str(exc))

    def _on_extend_loan(self) -> None:
        loan_id = self._selected_id(self.loans_table)
        if not loan_id:
            QMessageBox.information(self, "Выбор выдачи", "Выберите выдачу в таблице.")
            return
        days, ok = QInputDialog.getInt(
            self, "Продление выдачи", "На сколько дней продлить срок?", 7, 1, 30, 1
        )
        if not ok:
            return
        try:
            loan = self.service.extend_loan(loan_id=loan_id, extra_days=days)
            self.refresh_all()
            QMessageBox.information(
                self, "Срок продлён", f"Новая дата возврата: {loan.due_date.isoformat()}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка продления", str(exc))

    def _on_return_loan(self) -> None:
        loan_id = self._selected_id(self.loans_table)
        if not loan_id:
            QMessageBox.information(self, "Выбор выдачи", "Выберите выдачу для возврата.")
            return
        try:
            fine = self.service.return_copy(loan_id=loan_id)
            self.refresh_all()
            QMessageBox.information(
                self,
                "Возврат принят",
                f"Экземпляр возвращён в фонд.\nНачисленный штраф: {fine} тенге.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка возврата", str(exc))

    def _on_loan_details(self) -> None:
        loan_id = self._selected_id(self.loans_table)
        if not loan_id:
            QMessageBox.information(self, "Выбор выдачи", "Выберите выдачу в таблице.")
            return
        try:
            loan = self.service.get_loan(loan_id)
            dlg = _EntityDetailDialog(
                f"Выдача {loan.entity_id}",
                loan.get_summary(),
                loan.get_history(),
                parent=self,
            )
            dlg.exec_()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    # --- CRUD по читателям ---

    def _on_add_reader(self) -> None:
        dlg = _ReaderFormDialog(parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        try:
            reader = dlg.build_reader()
            self.service.register_reader(reader)
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка регистрации читателя", str(exc))

    def _on_edit_reader(self) -> None:
        reader_id = self._selected_id(self.readers_table)
        if not reader_id:
            QMessageBox.information(self, "Выбор читателя", "Выберите читателя в таблице.")
            return
        try:
            reader = self.service.get_reader(reader_id)
            dlg = _ReaderFormDialog(reader=reader, parent=self)
            if dlg.exec_() != QDialog.Accepted:
                return
            self.service.update_reader(
                reader_id=reader_id,
                name=dlg.name_edit.text().strip(),
                email=dlg.email_edit.text().strip(),
            )
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка редактирования читателя", str(exc))

    def _on_delete_reader(self) -> None:
        reader_id = self._selected_id(self.readers_table)
        if not reader_id:
            QMessageBox.information(self, "Выбор читателя", "Выберите читателя для удаления.")
            return
        try:
            self.service.delete_reader(reader_id)
            self.refresh_all()
        except Exception as exc:
            QMessageBox.warning(self, "Невозможно удалить читателя", str(exc))

    def _on_reader_details(self) -> None:
        reader_id = self._selected_id(self.readers_table)
        if not reader_id:
            QMessageBox.information(self, "Выбор читателя", "Выберите читателя в таблице.")
            return
        try:
            reader = self.service.get_reader(reader_id)
            dlg = _EntityDetailDialog(
                f"Читатель {reader.entity_id}",
                reader.get_summary(),
                reader.get_history(),
                parent=self,
            )
            dlg.exec_()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    # --- Очередь бронирования и паттерн «Стратегия» ---

    def _on_strategy_changed(self) -> None:
        key = self.strategy_combo.currentData()
        strategy = self.service.set_fine_strategy(key)
        self.statusBar().showMessage(
            f"Активная стратегия расчёта штрафов: {strategy.display_name}", 4000
        )

    def _on_create_reservation(self) -> None:
        books = list(self.service.books.values())
        readers = list(self.service.readers.values())
        if not books or not readers:
            QMessageBox.warning(self, "Недостаточно данных", "Сначала добавьте книги и читателей.")
            return

        reader_items = [f"{r.entity_id} — {r.name}" for r in readers]
        reader_choice, ok1 = QInputDialog.getItem(
            self, "Бронирование книги", "Выберите читателя:", reader_items, 0, False
        )
        if not ok1:
            return

        book_items = [f"{b.entity_id} — {b.title} ({b.author})" for b in books]
        book_choice, ok2 = QInputDialog.getItem(
            self, "Бронирование книги", "Выберите книгу:", book_items, 0, False
        )
        if not ok2:
            return

        reader_id = reader_choice.split(" — ")[0].strip()
        book_id = book_choice.split(" — ")[0].strip()

        try:
            res = self.service.create_reservation(reader_id=reader_id, book_id=book_id)
            self.refresh_all()
            QMessageBox.information(
                self,
                "Бронь оформлена",
                f"Заявка {res.entity_id} добавлена в очередь.\n"
                f"Как только экземпляр освободится, он автоматически закрепится за читателем.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Невозможно оформить бронь", str(exc))

    def _on_cancel_reservation(self) -> None:
        res_id = self._selected_id(self.reservations_table)
        if not res_id:
            QMessageBox.information(self, "Выбор записи", "Выберите строку бронирования в таблице.")
            return
        try:
            self.service.cancel_reservation(res_id)
            self.refresh_all()
            QMessageBox.information(self, "Бронь отменена", f"Бронирование {res_id} отменено.")
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка отмены брони", str(exc))

    # --- Импорт/экспорт JSON, отчёты и фоновые потоки ---

    def _on_import_json(self) -> None:
        try:
            stats = self.service.import_from_json()
            self.refresh_all()
            QMessageBox.information(
                self,
                "Импорт JSON -> SQLite",
                f"Импорт завершён без дубликатов:\n"
                f"Книг: +{stats['books']}, Экземпляров: +{stats['copies']}, "
                f"Читателей: +{stats['readers']}, Выдач: +{stats['loans']}, "
                f"Записей журнала: +{stats['logs']}.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка импорта", str(exc))

    def _on_manual_save(self) -> None:
        try:
            self.service.export_to_json()
            QMessageBox.information(
                self,
                "Экспорт JSON",
                "Актуальные данные из SQLite экспортированы в data/library_data.json и data/backup.json.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка экспорта", str(exc))

    def _on_open_report(self) -> None:
        dlg = ReportWindow(self.service, parent=self)
        dlg.exec_()
        self.refresh_all()

    def _on_open_background_tasks(self) -> None:
        dlg = BackgroundTasksDialog(self.service, parent=self)
        dlg.exec_()
        self.refresh_all()