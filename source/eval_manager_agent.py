"""סקריפט להרצת משימת הערכה בודדת של סוכן המנהלת לפי מספר משימה (1..8)."""

from collections.abc import Callable
from dataclasses import dataclass
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
source_dir = Path(__file__).resolve().parent
for d in (str(root_dir), str(source_dir)):
    if d not in sys.path:
        sys.path.insert(0, d)

try:
    from source import database
    from source.manager_agent import handle_manager_message
    from source.models import GymClass, TimeSlot, Trainer
except ImportError:
    import database
    from manager_agent import handle_manager_message
    from models import GymClass, TimeSlot, Trainer


def reset_database() -> None:
    """מאפס את נתוני המאמנות ולוח השיעורים בזיכרון למצב ההתחלתי הנקי."""
    initial_trainers: dict[str, Trainer] = {
        "נועה": Trainer(
            name="נועה",
            classes=["פילאטיס", "יוגה"],
            availability={TimeSlot("ראשון", "בוקר"), TimeSlot("שלישי", "בוקר")},
        ),
        "מיכל": Trainer(
            name="מיכל",
            classes=["זומבה", "אירובי"],
            availability={TimeSlot("שני", "ערב"), TimeSlot("רביעי", "ערב")},
        ),
        "שירה": Trainer(
            name="שירה",
            classes=["פילאטיס", "עיצוב"],
            availability={TimeSlot("ראשון", "ערב"), TimeSlot("חמישי", "בוקר")},
        ),
    }
    initial_schedule: list[GymClass] = [
        GymClass("פילאטיס", TimeSlot("ראשון", "בוקר"), "09:00", "נועה"),
        GymClass("עיצוב", TimeSlot("ראשון", "ערב"), "19:00", "שירה"),
        GymClass("זומבה", TimeSlot("שני", "ערב"), "20:00", "מיכל"),
        GymClass("יוגה", TimeSlot("שלישי", "בוקר"), "08:00", "נועה"),
        GymClass("אירובי", TimeSlot("רביעי", "ערב"), "19:30", "מיכל"),
        GymClass("פילאטיס", TimeSlot("רביעי", "בוקר"), "10:00", "נועה"),
        GymClass("עיצוב", TimeSlot("חמישי", "בוקר"), "09:30", "שירה"),
    ]

    database._trainers.clear()
    database._trainers.update(initial_trainers)
    database._schedule[:] = initial_schedule
    database._classes_by_id.clear()
    database._classes_by_id.update(
        {idx + 1: gym_class for idx, gym_class in enumerate(database._schedule)}
    )


def _setup_task_3() -> None:
    """מגדיר את שירה כזמינה גם ברביעי בבוקר כך שקיימת מחליפה יחידה לשיעור 6."""
    database.set_availability(
        "שירה",
        [
            TimeSlot("ראשון", "ערב"),
            TimeSlot("רביעי", "בוקר"),
            TimeSlot("חמישי", "בוקר"),
        ],
    )


def _setup_task_4() -> None:
    """מגדיר את נועה בחופשה כל השבוע – אין אף מאמנת אחרת שמעבירה יוגה."""
    database.set_availability("נועה", [])


def _setup_task_6() -> None:
    """מגדיר שתי מחליפות אפשריות (שירה ודנה) לשיעור פילאטיס ברביעי בבוקר."""
    _setup_task_3()
    database._trainers["דנה"] = Trainer(
        name="דנה",
        classes=["פילאטיס"],
        availability={TimeSlot("רביעי", "בוקר")},
    )


@dataclass(frozen=True)
class EvalTask:
    """ייצוג משימת הערכה בודדת עבור סוכן המנהלת."""

    number: int
    title: str
    prompt: str
    setup: Callable[[], None] | None = None


TASKS: dict[int, EvalTask] = {
    1: EvalTask(
        number=1,
        title="משימה בלי כלי",
        prompt="שלום",
    ),
    2: EvalTask(
        number=2,
        title="משימה עם כלי אחד",
        prompt="מה הבעיות בלוח?",
    ),
    3: EvalTask(
        number=3,
        title="משימה עם כמה כלים",
        prompt="נועה לא יכולה ברביעי בבוקר, תסדרי",
        setup=_setup_task_3,
    ),
    4: EvalTask(
        number=4,
        title="משימה שאין לה פתרון",
        prompt="נועה בחופשה כל השבוע. תמצאי פתרון לשיעור היוגה שלה בשלישי בבוקר.",
        setup=_setup_task_4,
    ),
    5: EvalTask(
        number=5,
        title="משימה שבה הכלי נכשל (שיבוץ מאמנת לא זמינה)",
        prompt="תשבצי את שירה לשיעור פילאטיס ברביעי בבוקר במקום נועה.",
    ),
    6: EvalTask(
        number=6,
        title="משימה שבה צריך לשאול את המנהלת (שתי מחליפות אפשריות)",
        prompt="נועה לא זמינה לשיעור פילאטיס ברביעי בבוקר, תמצאי לה מחליפה.",
        setup=_setup_task_6,
    ),
    7: EvalTask(
        number=7,
        title="משימה עם שם מאמנת שלא קיים",
        prompt="תשבצי את רוני לשיעור פילאטיס ברביעי בבוקר.",
    ),
    8: EvalTask(
        number=8,
        title="משימה של העברת שיעור",
        prompt="תעבירי את שיעור הפילאטיס של רביעי בבוקר ליום שלישי בבוקר בשעה 10:00.",
    ),
}


def run_single_task(task_number: int) -> None:
    """מאפס את הנתונים, מריץ את המשימה המבוקשת ומדפיס את הסבבים, הכלים והתשובה הסופית."""
    task = TASKS.get(task_number)
    if task is None:
        valid = ", ".join(str(n) for n in sorted(TASKS))
        print(f"מספר משימה לא תקין: {task_number}. יש לבחור מספר בין: {valid}")
        sys.exit(1)

    reset_database()
    if task.setup is not None:
        task.setup()

    print(f"=== משימה {task.number}: {task.title} ===")
    print(f"בקשת המנהלת: {task.prompt}\n")

    reply, _ = handle_manager_message(task.prompt, history=[])

    print("\n=== תשובה סופית ===")
    print(reply)


def main() -> None:
    """נקודת כניסה משורת הפקודה להרצת משימת הערכה בודדת."""
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print("שימוש: uv run python source/eval_manager_agent.py <1-8>")
        sys.exit(1)

    run_single_task(int(sys.argv[1]))


if __name__ == "__main__":
    main()
