from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QPushButton,
    QTabWidget,
    QWidget,
    QTextEdit,
    QHeaderView,
    QMessageBox,
    QSpinBox,
)
from services.services import LibraryService


class ReportWindow(QDialog):
    """Аналитический отчёт библиотеки: агрегаты, ORM GROUP BY / JOIN / пагинация и журнал."""

    def __init__(self, service: LibraryService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("Аналитический отчёт и ORM-запросы (SQLite)")
        self.setMinimumSize(860, 560)

        layout = QVBoxLayout(self)

        self.summary_label = QLabel()
        self.summary_label.setStyleSheet("padding: 8px; background: #f3f6fa; border-radius: 4px;")
        layout.addWidget(self.summary_label)

        tabs = QTabWidget()

        # Вкладка 1: ORM GROUP BY (COUNT / SUM)
        grp_tab = QWidget()
        grp_layout = QVBoxLayout(grp_tab)
        grp_layout.addWidget(QLabel("Агрегация по книгам (SQL GROUP BY + COUNT + SUM):"))
        self.rating_table = QTableWidget(0, 6)
        self.rating_table.setHorizontalHeaderLabels(
            ["ID", "Название", "Тип", "Экземпляров (COUNT)", "Выдач (COUNT)", "Штрафы (SUM, тг)"]
        )
        self.rating_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.rating_table.setEditTriggers(QTableWidget.NoEditTriggers)
        grp_layout.addWidget(self.rating_table)
        tabs.addTab(grp_tab, "1. Сводка GROUP BY (COUNT/SUM)")

        # Вкладка 2: ORM JOIN + Пагинация выдач
        join_tab = QWidget()
        join_layout = QVBoxLayout(join_tab)

        page_bar = QHBoxLayout()
        page_bar.addWidget(QLabel("Страница выдач:"))
        self.page_spin = QSpinBox()
        self.page_spin.setRange(1, 999)
        self.page_spin.setValue(1)
        page_bar.addWidget(self.page_spin)

        page_bar.addWidget(QLabel("Записей на странице:"))
        self.page_size_spin = QSpinBox()
        self.page_size_spin.setRange(1, 100)
        self.page_size_spin.setValue(5)
        page_bar.addWidget(self.page_size_spin)

        self.page_info_label = QLabel()
        page_bar.addWidget(self.page_info_label)
        page_bar.addStretch()
        join_layout.addLayout(page_bar)

        self.join_table = QTableWidget(0, 6)
        self.join_table.setHorizontalHeaderLabels(
            ["ID выдачи", "Читатель (JOIN)", "Книга (JOIN)", "Инв. № (JOIN)", "Срок возврата", "Статус"]
        )
        self.join_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.join_table.setEditTriggers(QTableWidget.NoEditTriggers)
        join_layout.addWidget(self.join_table)
        tabs.addTab(join_tab, "2. JOIN и пагинация выдач")

        # Вкладка 3: Просроченные выдачи
        ov_tab = QWidget()
        ov_layout = QVBoxLayout(ov_tab)
        self.overdue_table = QTableWidget(0, 6)
        self.overdue_table.setHorizontalHeaderLabels(
            ["ID выдачи", "Читатель", "Книга", "Экземпляр", "Просрочка (дн.)", "Штраф (тенге)"]
        )
        self.overdue_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.overdue_table.setEditTriggers(QTableWidget.NoEditTriggers)
        ov_layout.addWidget(self.overdue_table)
        tabs.addTab(ov_tab, "3. Просроченные выдачи")

        # Вкладка 4: Журнал операций (таблица operation_logs)
        log_tab = QWidget()
        log_layout = QVBoxLayout(log_tab)
        self.logs_edit = QTextEdit()
        self.logs_edit.setReadOnly(True)
        log_layout.addWidget(self.logs_edit)
        tabs.addTab(log_tab, "4. Журнал операций (SQLite)")

        layout.addWidget(tabs)

        btn_row = QHBoxLayout()
        accrue_btn = QPushButton("Пересчитать и начислить штрафы за просрочку")
        close_btn = QPushButton("Закрыть")
        btn_row.addWidget(accrue_btn)
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self.page_spin.valueChanged.connect(self.refresh_report)
        self.page_size_spin.valueChanged.connect(self.refresh_report)
        accrue_btn.clicked.connect(self._on_accrue_fines)
        close_btn.clicked.connect(self.accept)

        self.refresh_report()

    def refresh_report(self) -> None:
        stats = self.service.get_analytics_summary()
        self.summary_label.setText(
            f"<b>Сводка по фонду (SQLite):</b> Книг: {stats['total_books']} | "
            f"Экземпляров: {stats['total_copies']} (свободно: {stats['available_copies']}) | "
            f"Читателей: {stats['total_readers']}<br>"
            f"<b>Выдачи и финансы:</b> Активных выдач: {stats['active_loans_count']} | "
            f"Просрочено: {stats['overdue_loans_count']} | "
            f"Начисленные штрафы: {stats['total_fines']} тенге | "
            f"Стоимость фонда: {stats['total_fund_value']} тенге"
        )

        # 1. GROUP BY (COUNT / SUM)
        grouped = self.service.get_grouped_book_stats()
        self.rating_table.setRowCount(len(grouped))
        for row, item in enumerate(grouped):
            self.rating_table.setItem(row, 0, QTableWidgetItem(item["book_id"]))
            self.rating_table.setItem(row, 1, QTableWidgetItem(item["title"]))
            self.rating_table.setItem(row, 2, QTableWidgetItem(item["book_type"]))
            self.rating_table.setItem(row, 3, QTableWidgetItem(str(item["copies_count"])))
            self.rating_table.setItem(row, 4, QTableWidgetItem(str(item["loans_count"])))
            self.rating_table.setItem(row, 5, QTableWidgetItem(str(item["total_fines"])))

        # 2. JOIN + пагинация
        page = self.page_spin.value()
        page_size = self.page_size_spin.value()
        paged_loans, total_loans = self.service.get_loans_paginated(page=page, page_size=page_size)
        joined_map = {item["loan_id"]: item for item in self.service.get_loans_joined()}
        self.page_info_label.setText(f"Показано {len(paged_loans)} из {total_loans} записей")

        self.join_table.setRowCount(len(paged_loans))
        for row, ln in enumerate(paged_loans):
            j = joined_map.get(ln.entity_id, {})
            self.join_table.setItem(row, 0, QTableWidgetItem(ln.entity_id))
            self.join_table.setItem(row, 1, QTableWidgetItem(j.get("reader_name", ln.reader_id)))
            self.join_table.setItem(row, 2, QTableWidgetItem(j.get("book_title", ln.book_id)))
            self.join_table.setItem(row, 3, QTableWidgetItem(j.get("inventory_number", ln.copy_id)))
            self.join_table.setItem(row, 4, QTableWidgetItem(ln.due_date.isoformat()))
            self.join_table.setItem(
                row, 5, QTableWidgetItem("Возвращена" if ln.returned else "Активна")
            )

        # 3. Просроченные выдачи
        overdue = stats["overdue_items"]
        self.overdue_table.setRowCount(len(overdue))
        for row, item in enumerate(overdue):
            self.overdue_table.setItem(row, 0, QTableWidgetItem(item["loan_id"]))
            self.overdue_table.setItem(row, 1, QTableWidgetItem(item["reader_name"]))
            self.overdue_table.setItem(row, 2, QTableWidgetItem(item["book_title"]))
            self.overdue_table.setItem(row, 3, QTableWidgetItem(item["copy_id"]))
            self.overdue_table.setItem(row, 4, QTableWidgetItem(str(item["overdue_days"])))
            self.overdue_table.setItem(row, 5, QTableWidgetItem(str(item["fine"])))

        # 4. Журнал операций
        logs = [str(rec) for rec in self.service.operation_logs]
        self.logs_edit.setPlainText("\n".join(logs) if logs else "Журнал предметных операций пуст.")

    def _on_accrue_fines(self) -> None:
        updated = self.service.accrue_overdue_fines()
        self.refresh_report()
        QMessageBox.information(
            self,
            "Расчёт просрочки",
            f"Транзакция выполнена. Обновлено просроченных выдач: {len(updated)}.",
        )