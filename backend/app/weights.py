"""Share redistribution: pinned offers keep their share, the rest split the remainder evenly."""
from dataclasses import dataclass


@dataclass
class Item:
    key: int
    share: int
    pinned: bool
    active: bool


class WeightError(ValueError):
    pass


def rebalance(items: list[Item]) -> dict[int, int]:
    """Return {key: share}. Removed items get 0; shares of active items sum to 100."""
    result = {i.key: 0 for i in items}
    active = [i for i in items if i.active]
    if not active:
        return result
    pinned = [i for i in active if i.pinned]
    free = [i for i in active if not i.pinned]
    pinned_sum = sum(i.share for i in pinned)
    if pinned_sum > 100:
        raise WeightError("Сумма закреплённых долей больше 100%")
    for i in pinned:
        result[i.key] = i.share
    if not free:
        if pinned_sum != 100:
            raise WeightError("Все офферы закреплены, но сумма долей не 100%")
        return result
    rest = 100 - pinned_sum
    base, extra = divmod(rest, len(free))
    for n, i in enumerate(free):
        result[i.key] = base + (1 if n < extra else 0)
    return result
