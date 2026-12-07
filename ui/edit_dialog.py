from decimal import Decimal
from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QFormLayout,
    QLineEdit,
    QSpinBox,
    QDoubleSpinBox,
    QComboBox,
    QDialogButtonBox,
    QMessageBox,
    QLabel,
)
from models.books import Book, PrintedBook, EBook, AudioBook
from models.entities import BookCopy, Reader


class BookEditDialog(QDialog):
    """Диалог создания и редактирования книги (PrintedBook / EBook / AudioBook)."""

    def __init__(self, book: Book | None = None, parent=None):
        super().__init__(parent)
        self.book = book
        self.result_book: Book | None = None
        self.setWindowTitle("Редактировать книгу" if book else "Добавить книгу")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("Например: B-01")

        self.type_combo = QComboBox()
        self.type_combo.addItem("Печатная книга (14 дн.)", "PrintedBook")
        self.type_combo.addItem("Электронная книга (21 дн.)", "EBook")
        self.type_combo.addItem("Аудиокнига (10 дн.)", "AudioBook")

        self.title_edit = QLineEdit()
        self.author_edit = QLineEdit()

        self.year_spin = QSpinBox()
        self.year_spin.setRange(1400, 2100)
        self.year_spin.setValue(2024)

        self.pages_spin = QSpinBox()
        self.pages_spin.setRange(1, 20000)
        self.pages_spin.setValue(300)

        self.price_spin = QDoubleSpinBox()
        self.price_spin.setRange(0.0, 10_000_000.0)
        self.price_spin.setDecimals(2)
        self.price_spin.setValue(2500.00)

        self.extra_label = QLabel("Тип обложки:")
        self.extra_edit = QLineEdit("Твердый")

        form.addRow("ID книги:", self.id_edit)
        form.addRow("Тип издания:", self.type_combo)
        form.addRow("Название:", self.title_edit)
        form.addRow("Автор:", self.author_edit)
        form.addRow("Год издания:", self.year_spin)
        form.addRow("Страниц:", self.pages_spin)
        form.addRow("Цена (тенге):", self.price_spin)
        form.addRow(self.extra_label, self.extra_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.type_combo.currentIndexChanged.connect(self._update_extra_field)

        if self.book is not None:
            self._populate_from_book(self.book)

    def _update_extra_field(self) -> None:
        b_type = self.type_combo.currentData()
        if b_type == "PrintedBook":
            self.extra_label.setText("Тип обложки:")
            if self.book is None:
                self.extra_edit.setText("Твердый")
        elif b_type == "EBook":
            self.extra_label.setText("Формат файла:")
            if self.book is None:
                self.extra_edit.setText("PDF")
        else:
            self.extra_label.setText("Длительность (часы):")
            if self.book is None:
                self.extra_edit.setText("10.0")

    def _populate_from_book(self, book: Book) -> None:
        self.id_edit.setText(book.entity_id)
        self.id_edit.setEnabled(False)
        idx = self.type_combo.findData(book.__class__.__name__)
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)
        self.type_combo.setEnabled(False)

        self.title_edit.setText(book.title)
        self.author_edit.setText(book.author)
        self.year_spin.setValue(book.year)
        self.pages_spin.setValue(book.pages)
        self.price_spin.setValue(float(book.price))

        if isinstance(book, PrintedBook):
            self.extra_label.setText("Тип обложки:")
            self.extra_edit.setText(book.cover_type)
        elif isinstance(book, EBook):
            self.extra_label.setText("Формат файла:")
            self.extra_edit.setText(book.file_format)
        elif isinstance(book, AudioBook):
            self.extra_label.setText("Длительность (часы):")
            self.extra_edit.setText(str(book.duration_hours))

    def _on_accept(self) -> None:
        entity_id = self.id_edit.text().strip()
        title = self.title_edit.text().strip()
        author = self.author_edit.text().strip()
        year = self.year_spin.value()
        pages = self.pages_spin.value()
        price = Decimal(f"{self.price_spin.value():.2f}")
        b_type = self.type_combo.currentData()
        extra = self.extra_edit.text().strip()

        # Уровень 1: предварительная валидация ввода в GUI
        if not entity_id or not title or not author:
            QMessageBox.warning(self, "Ошибка ввода", "Заполните ID, название и автора книги.")
            return

        try:
            if b_type == "PrintedBook":
                self.result_book = PrintedBook(
                    entity_id, title, author, year, pages, price, extra or "Твердый"
                )
            elif b_type == "EBook":
                self.result_book = EBook(
                    entity_id, title, author, year, pages, price, extra or "PDF"
                )
            else:
                duration = float(extra or "8.0")
                self.result_book = AudioBook(
                    entity_id, title, author, year, pages, price, duration
                )
            self.accept()
        except ValueError as exc:
            QMessageBox.warning(self, "Ошибка валидации", str(exc))


class CopyEditDialog(QDialog):
    """Диалог создания/редактирования экземпляра книги (BookCopy)."""

    def __init__(self, book_id: str, copy: BookCopy | None = None, parent=None):
        super().__init__(parent)
        self.book_id = book_id
        self.copy = copy
        self.result_copy: BookCopy | None = None
        self.setWindowTitle("Редактировать экземпляр" if copy else "Добавить экземпляр книги")
        self.setMinimumWidth(360)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("Например: C-01")

        self.inv_edit = QLineEdit()
        self.inv_edit.setPlaceholderText("Например: INV-1001")

        self.cond_combo = QComboBox()
        self.cond_combo.addItems(["Отличное", "Хорошее", "Удовлетворительное"])

        form.addRow("ID книги:", QLabel(book_id))
        form.addRow("ID экземпляра:", self.id_edit)
        form.addRow("Инвентарный №:", self.inv_edit)
        form.addRow("Состояние:", self.cond_combo)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if copy is not None:
            self.id_edit.setText(copy.entity_id)
            self.id_edit.setEnabled(False)
            self.inv_edit.setText(copy.inventory_number)
            self.cond_combo.setCurrentText(copy.condition)

    def _on_accept(self) -> None:
        c_id = self.id_edit.text().strip()
        inv = self.inv_edit.text().strip()
        cond = self.cond_combo.currentText()
        if not c_id or not inv:
            QMessageBox.warning(self, "Ошибка ввода", "Укажите ID экземпляра и инвентарный номер.")
            return
        try:
            self.result_copy = BookCopy(c_id, self.book_id, inv, True, cond)
            self.accept()
        except ValueError as exc:
            QMessageBox.warning(self, "Ошибка валидации", str(exc))


class ReaderEditDialog(QDialog):
    """Диалог создания и редактирования читателя (Reader)."""

    def __init__(self, reader: Reader | None = None, parent=None):
        super().__init__(parent)
        self.reader = reader
        self.result_reader: Reader | None = None
        self.setWindowTitle("Редактировать читателя" if reader else "Зарегистрировать читателя")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("Например: R-01")
        self.name_edit = QLineEdit()
        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText("user@example.com")

        form.addRow("ID читателя:", self.id_edit)
        form.addRow("ФИО:", self.name_edit)
        form.addRow("Email:", self.email_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if reader is not None:
            self.id_edit.setText(reader.entity_id)
            self.id_edit.setEnabled(False)
            self.name_edit.setText(reader.name)
            self.email_edit.setText(reader.email)

    def _on_accept(self) -> None:
        r_id = self.id_edit.text().strip()
        name = self.name_edit.text().strip()
        email = self.email_edit.text().strip()
        if not r_id or not name or "@" not in email:
            QMessageBox.warning(self, "Ошибка ввода", "Укажите корректные ID, ФИО и Email (с символом @).")
            return
        try:
            self.result_reader = Reader(r_id, name, email)
            self.accept()
        except ValueError as exc:
            QMessageBox.warning(self, "Ошибка валидации", str(exc))


class IssueLoanDialog(QDialog):
    """Диалог выдачи экземпляра книги читателю."""

    def __init__(self, readers: list[Reader], copies_with_titles: list[tuple[BookCopy, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Выдать экземпляр книги")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.reader_combo = QComboBox()
        for r in readers:
            self.reader_combo.addItem(f"{r.entity_id} — {r.name}", r.entity_id)

        self.copy_combo = QComboBox()
        for copy, title in copies_with_titles:
            status = "Доступен" if copy.is_available else "ЗАНЯТ"
            self.copy_combo.addItem(
                f"{copy.entity_id} ({copy.inventory_number}) — «{title}» [{status}]",
                copy.entity_id,
            )

        form.addRow("Читатель:", self.reader_combo)
        form.addRow("Экземпляр книги:", self.copy_combo)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_accept(self) -> None:
        if self.reader_combo.count() == 0 or self.copy_combo.count() == 0:
            QMessageBox.warning(self, "Недостаточно данных", "Нужен хотя бы один читатель и один экземпляр книги.")
            return
        self.accept()

    def get_selected_ids(self) -> tuple[str, str]:
        return self.reader_combo.currentData(), self.copy_combo.currentData()