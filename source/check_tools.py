"""סקריפט בדיקה להרצת סוכן המאמנות (trainer_agent) על סדרת הודעות של נועה."""

import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
source_dir = Path(__file__).resolve().parent
for d in (str(root_dir), str(source_dir)):
    if d not in sys.path:
        sys.path.insert(0, d)

try:
    from source.trainer_agent import handle_trainer_message
except ImportError:
    from trainer_agent import handle_trainer_message

TRAINER_NAME: str = "נועה"
MESSAGES: list[str] = [
    "זמינה רק בערבים מראשון עד חמישי",
    "מתי אני זמינה?",
    "אילו שיעורים יש לי?",
    "זמינה ביום רביעי בבוקר",
]


def main() -> None:
    """מריץ את ארבע הודעות הבדיקה עבור נועה ומדפיס כל הודעה ואת תשובת הסוכן."""
    for message in MESSAGES:
        print(f"הודעה: {message}")
        answer = handle_trainer_message(TRAINER_NAME, message)
        print(f"תשובה: {answer}")
        print("-" * 50)


if __name__ == "__main__":
    main()
