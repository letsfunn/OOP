from abc import ABC, abstractmethod
from decimal import Decimal
from models.books import Book


class FineStrategy(ABC):
    """Паттерн «Стратегия»: абстрактный интерфейс расчёта штрафа за просрочку."""

    key: str = "base"
    display_name: str = "Базовая стратегия"

    @abstractmethod
    def calculate_fine(self, book: Book, overdue_days: int) -> Decimal:
        """Рассчитывает итоговый штраф для книги с учётом дней просрочки."""
        raise NotImplementedError


class StandardFineStrategy(FineStrategy):
    """Стандартный тариф (100% от базовой ставки издания)."""

    key = "standard"
    display_name = "Стандартный тариф (100%)"

    def calculate_fine(self, book: Book, overdue_days: int) -> Decimal:
        return book.calculate_fine(overdue_days)


class StudentDiscountFineStrategy(FineStrategy):
    """Льготный студенческий тариф (скидка 50% на штраф)."""

    key = "student"
    display_name = "Льготный студенческий (50%)"

    def calculate_fine(self, book: Book, overdue_days: int) -> Decimal:
        base = book.calculate_fine(overdue_days)
        return (base * Decimal("0.50")).quantize(Decimal("0.01"))


class StrictFineStrategy(FineStrategy):
    """Строгий тариф для редкого/повышенного спроса (коэффициент x2)."""

    key = "strict"
    display_name = "Строгий тариф (x2)"

    def calculate_fine(self, book: Book, overdue_days: int) -> Decimal:
        base = book.calculate_fine(overdue_days)
        return (base * Decimal("2.00")).quantize(Decimal("0.01"))


FINE_STRATEGIES: dict[str, FineStrategy] = {
    "standard": StandardFineStrategy(),
    "student": StudentDiscountFineStrategy(),
    "strict": StrictFineStrategy(),
}


def get_fine_strategy(key: str) -> FineStrategy:
    if key not in FINE_STRATEGIES:
        raise ValueError(f"Неизвестная стратегия расчёта штрафа: '{key}'.")
    return FINE_STRATEGIES[key]