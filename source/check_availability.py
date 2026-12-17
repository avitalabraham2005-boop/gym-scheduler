"""סקריפט הערכה לפענוח הודעות זמינות מתוך design/availability_eval.md והדפסת אחוז הצלחה."""

import re
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
source_dir = Path(__file__).resolve().parent
for d in (str(root_dir), str(source_dir)):
    if d not in sys.path:
        sys.path.insert(0, d)

try:
    from source.availability_ai import parse_availability
    from source.models import DAYS, PARTS_OF_DAY, TimeSlot
except ImportError:
    from availability_ai import parse_availability
    from models import DAYS, PARTS_OF_DAY, TimeSlot

EVAL_PATH: Path = root_dir / "design" / "availability_eval.md"
_SLOT_PAIR_RE = re.compile(r"\(([^,()]+),\s*([^,()]+)\)")


def load_eval_cases(path: Path = EVAL_PATH) -> list[tuple[str, list[TimeSlot]]]:
    """קורא את דוגמאות ההערכה מטבלת ה-Markdown בקובץ ומחזיר זוגות של (הודעה, משבצות צפויות)."""
    cases: list[tuple[str, list[TimeSlot]]] = []
    content = path.read_text(encoding="utf-8")

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue

        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 4 or not cells[0].isdigit():
            continue

        raw_message = cells[2].strip("`").strip()
        if len(raw_message) >= 2 and raw_message.startswith('"') and raw_message.endswith('"'):
            message = raw_message[1:-1]
        else:
            message = raw_message

        raw_expected = cells[3]
        expected_slots = [
            TimeSlot(day=day.strip(), part=part.strip())
            for day, part in _SLOT_PAIR_RE.findall(raw_expected)
        ]
        cases.append((message, expected_slots))

    return cases


def _sort_slots(slots: list[TimeSlot]) -> list[TimeSlot]:
    """ממיין משבצות זמן לפי סדר ימות השבוע וחלקי היום לתצוגה אחידה."""
    day_order = {day: idx for idx, day in enumerate(DAYS)}
    part_order = {part: idx for idx, part in enumerate(PARTS_OF_DAY)}
    return sorted(
        slots,
        key=lambda s: (day_order.get(s.day, 99), part_order.get(s.part, 99)),
    )


def _format_slots(slots: list[TimeSlot]) -> str:
    """ממיר רשימת משבצות זמן למחרוזת קריאה לתצוגה בטבלה."""
    ordered = _sort_slots(slots)
    if not ordered:
        return "[]"
    return ", ".join(f"({slot.day}, {slot.part})" for slot in ordered)


def main() -> None:
    """טוען את דוגמאות ההערכה, מריץ את הפענוח, מדפיס טבלת השוואה ובסוף אחוז הצלחה."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    test_cases = load_eval_cases()
    rows: list[tuple[str, str, str, str]] = []
    passed = 0

    for idx, (message, expected) in enumerate(test_cases, start=1):
        actual = parse_availability(message)
        is_match = set(actual) == set(expected)
        if is_match:
            passed += 1
        display_msg = message if message else '"" (ריקה)'
        rows.append(
            (
                f"{idx}. {display_msg}",
                _format_slots(expected),
                _format_slots(actual),
                "תואם" if is_match else "לא תואם",
            )
        )

    headers = ("הודעה", "תוצאה צפויה", "תוצאה בפועל", "תואם או לא")
    col_widths = [
        max(len(headers[i]), *(len(row[i]) for row in rows))
        for i in range(len(headers))
    ]

    def format_row(cols: tuple[str, str, str, str]) -> str:
        return " | ".join(col.ljust(col_widths[i]) for i, col in enumerate(cols))

    separator = "-+-".join("-" * w for w in col_widths)
    print("\n" + format_row(headers))
    print(separator)
    for row in rows:
        print(format_row(row))

    total = len(test_cases)
    success_pct = (passed / total * 100.0) if total else 0.0
    print(f"\nאחוז הצלחה: {success_pct:.1f}% ({passed}/{total})")


if __name__ == "__main__":
    main()
