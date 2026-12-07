class LibraryError(Exception):
    """Базовое предметное исключение библиотечной системы."""
    pass


class BookNotAvailableError(LibraryError):
    """Экземпляр книги отсутствует или уже выдан другому читателю."""
    pass


class DuplicateReturnError(LibraryError):
    """Попытка повторно вернуть уже сданный экземпляр."""
    pass


class LoanExtensionError(LibraryError):
    """Невозможно продлить выдачу (просрочка, лимит продлений или книга уже сдана)."""
    pass


class EntityNotFoundError(LibraryError):
    """Запрашиваемая сущность с указанным ID не найдена."""
    pass


class DuplicateEntityError(LibraryError):
    """Сущность с таким идентификатором уже зарегистрирована."""
    pass


class EntityInUseError(LibraryError):
    """Невозможно удалить сущность, так как на неё ссылаются связанные объекты."""
    pass

class ExternalSyncError(LibraryError):
    """Ошибка получения или валидации данных внешнего HTTP-каталога."""
    pass

class ReservationError(LibraryError):
    """Ошибка при оформлении, подтверждении или отмене бронирования книги."""
    pass