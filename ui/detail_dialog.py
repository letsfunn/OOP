from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QPushButton,
    QTextEdit,
    QMessageBox,
    QHeaderView,
)
from exceptions.domain_errors import LibraryError
from services.library_service import LibraryService
from ui.edit_dialog import CopyEditDialog


class BookDetailDialog(QDialog):
    """Окно просмотра экземпляров конкретной книги (1:N) и её истории операций."""

    def __init__(self, service: LibraryService, book_id: str, parent=None):
        super().__init__(parent)
        self.service = service
        self.book_id = book_id
        book = self.service.get_book(book_id)

        self.setWindowTitle(f"Экземпляры и история: «{book.title}»")
        self.setMinimumSize(640, 460)

        layout = QVBoxLayout(self)
        self.info_label = QLabel(f"<b>{book.get_summary()}</b> | Срок выдачи: {book.get_loan_period()} дн.")
        layout.addWidget(self.info_label)

        self.copies_table = QTableWidget(0, 4)
        self.copies_table.setHorizontalHeaderLabels(["ID экземпляра", "Инв. номер", "Состояние", "Статус"])
        self.copies_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.copies_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.copies_table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.copies_table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Добавить экземпляр")
        edit_btn = QPushButton("Изменить экземпляр")
        del_btn = QPushButton("Удалить экземпляр")
        btn_row.addWidget(add_btn)
        btn_row.addWidget(edit_btn)
        btn_row.addWidget(del_btn)
        layout.addLayout(btn_row)

        layout.addWidget(QLabel("<b>Журнал событий книги (HistoryMixin):</b>"))
        self.history_box = QTextEdit()
        self.history_box.setReadOnly(True)
        layout.addWidget(self.history_box)

        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

        add_btn.clicked.connect(self._add_copy)
        edit_btn.clicked.connect(self._edit_copy)
        del_btn.clicked.connect(self._delete_copy)

        self.refresh()

    def refresh(self) -> None:
        book = self.service.get_book(self.book_id)
        copies = self.service.get_copies_for_book(self.book_id)
        self.copies_table.setRowCount(len(copies))

        for row, c in enumerate(copies):
            id_item = QTableWidgetItem(c.entity_id)
            id_item.setData(Qt.UserRole, c.entity_id)
            self.copies_table.setItem(row, 0, id_item)
            self.copies_table.setItem(row, 1, QTableWidgetItem(c.inventory_number))
            self.copies_table.setItem(row, 2, QTableWidgetItem(c.condition))
            self.copies_table.setItem(row, 3, QTableWidgetItem("Доступен" if c.is_available else "Выдан"))

        history = book.get_history()
        self.history_box.setPlainText("\n".join(history) if history else "Событий пока нет.")

    def _selected_copy_id(self) -> str | None:
        row = self.copies_table.currentRow()
        if row < 0:
            return None
        return self.copies_table.item(row, 0).data(Qt.UserRole)

    def _add_copy(self) -> None:
        dlg = CopyEditDialog(self.book_id, parent=self)
        if dlg.exec_() == QDialog.Accepted and dlg.result_copy:
            try:
                self.service.add_copy(dlg.result_copy)
                self.service.save_state()
                self.refresh()
            except LibraryError as exc:
                QMessageBox.warning(self, "Ошибка", str(exc))

    def _edit_copy(self) -> None:
        c_id = self._selected_copy_id()
        if not c_id:
            QMessageBox.information(self, "Выбор", "Выберите экземпляр в таблице.")
            return
        copy = self.service.get_copy(c_id)
        dlg = CopyEditDialog(self.book_id, copy=copy, parent=self)
        if dlg.exec_() == QDialog.Accepted and dlg.result_copy:
            try:
                self.service.update_copy(
                    c_id,
                    dlg.result_copy.inventory_number,
                    dlg.result_copy.condition,
                )
                self.service.save_state()
                self.refresh()
            except (LibraryError, ValueError) as exc:
                QMessageBox.warning(self, "Ошибка", str(exc))

    def _delete_copy(self) -> None:
        c_id = self._selected_copy_id()
        if not c_id:
            QMessageBox.information(self, "Выбор", "Выберите экземпляр для удаления.")
            return
        reply = QMessageBox.question(
            self,
            "Подтверждение удаления",
            f"Удалить экземпляр '{c_id}'?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            self.service.delete_copy(c_id)
            self.service.save_state()
            self.refresh()
        except LibraryError as exc:
            QMessageBox.warning(self, "Запрет удаления", str(exc))