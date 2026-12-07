import sys
from pathlib import Path
from PyQt5.QtWidgets import QApplication, QMessageBox
from storage.db import create_sqlite_engine
from storage.repository import LibraryRepository
from storage.json_repository import JsonRepository
from services.services import LibraryService
from ui.main_window import MainWindow


BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "data" / "library.db"
JSON_PATH = BASE_DIR / "data" / "library_data.json"
BACKUP_PATH = BASE_DIR / "data" / "backup.json"


def main() -> int:
    app = QApplication(sys.argv)

    try:
        engine = create_sqlite_engine(DB_PATH)
        orm_repo = LibraryRepository(engine)
        json_repo = JsonRepository(file_path=JSON_PATH, backup_path=BACKUP_PATH)
        service = LibraryService(repository=orm_repo, json_repository=json_repo)

        # Первичная миграция из JSON в SQLite, если база пустая, а файл JSON существует
        if not service.books and JSON_PATH.exists():
            service.import_from_json()
    except Exception as exc:
        QMessageBox.critical(
            None,
            "Ошибка инициализации SQLite",
            f"Не удалось инициализировать базу данных {DB_PATH}:\n{exc}",
        )
        return 1

    window = MainWindow(service)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())