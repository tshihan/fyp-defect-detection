"""Small formatting helpers shared by the services that write plain-language text for QA engineers."""
from datetime import datetime


def pretty(cls: str) -> str:
    return cls.replace("_", " ").capitalize()


def and_join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def when(iso: str) -> str:
    """'2026-11-18T16:06:03' -> '18 Nov 2026, 16:06'."""
    return datetime.fromisoformat(iso).strftime("%-d %b %Y, %H:%M")


def day(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%-d %b %Y")


def duration(seconds: float) -> str:
    m = int(seconds // 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min" if m else f"{int(seconds)} s"


def pair(a: float, b: float) -> str:
    """'0.721 to 0.720', with a 4th decimal when 3 would hide the change."""
    nd = 4 if f"{a:.3f}" == f"{b:.3f}" and a != b else 3
    return f"{a:.{nd}f} to {b:.{nd}f}"


def signed(x: float, digits: int = 3) -> str:
    return f"{'+' if x >= 0 else '−'}{abs(x):.{digits}f}"


def per100_pair(m: dict) -> tuple[int, int]:
    """(defects caught, false alarms) out of 100, from recall and precision."""
    return round(m["recall"] * 100), round((1 - m["precision"]) * 100)


def tradeoff(base: dict, new: dict, numbers: bool = False) -> str:
    """'catches more defects but raises slightly more false alarms', from the recall/precision change."""
    (c0, a0), (c1, a1) = per100_pair(base), per100_pair(new)
    caught = ("catches more defects" if c1 > c0 else "catches fewer defects" if c1 < c0
              else "catches about as many defects")
    if numbers and c1 != c0:
        caught += f" ({c0} → {c1} of every 100)"
    alarms = ("raises fewer false alarms" if a1 < a0 else "raises about as many false alarms" if a1 == a0
              else "raises a few more false alarms" if a1 - a0 <= 10 else "raises more false alarms")
    return f"{caught} {'and' if (c1 >= c0) == (a1 <= a0) else 'but'} {alarms}"
