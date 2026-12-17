"""שכבת מסד הנתונים וניהול המצב (State / Repository).

מודול זה אחראי בלעדית על שליפה, שמירה ועדכון של נתוני המאמנות ולוח השיעורים.
בגרסת ה-MVP המימוש מנוהל בזיכרון, אך הממשק מוגדר כך שניתן יהיה להחליפו
באחסון קבוע (כגון קובץ JSON או מסד נתונים SQLite) מבלי לשנות אף מודול אחר.
"""

try:
    from source.models import GymClass, TimeSlot, Trainer
except ImportError:
    from models import GymClass, TimeSlot, Trainer

# נתוני דוגמה בזיכרון
_trainers: dict[str, Trainer] = {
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

_schedule: list[GymClass] = [
    GymClass("פילאטיס", TimeSlot("ראשון", "בוקר"), "09:00", "נועה"),
    GymClass("עיצוב", TimeSlot("ראשון", "ערב"), "19:00", "שירה"),
    GymClass("זומבה", TimeSlot("שני", "ערב"), "20:00", "מיכל"),
    GymClass("יוגה", TimeSlot("שלישי", "בוקר"), "08:00", "נועה"),
    GymClass("אירובי", TimeSlot("רביעי", "ערב"), "19:30", "מיכל"),
    GymClass("פילאטיס", TimeSlot("רביעי", "בוקר"), "10:00", "נועה"),
    GymClass("עיצוב", TimeSlot("חמישי", "בוקר"), "09:30", "שירה"),
]

# מיפוי מזהה שיעור פשוט (1..N) לאובייקט השיעור בלוח
_classes_by_id: dict[int, GymClass] = {
    idx + 1: gym_class for idx, gym_class in enumerate(_schedule)
}

MAX_SCHEDULE_HISTORY: int = 10
_schedule_history: list[tuple[list[tuple[int, GymClass]], str]] = []


def _save_schedule_snapshot(description: str) -> None:
    """שומר עותק מלא של הלוח הנוכחי בהיסטוריית השינויים (עד 10 עותקים אחרונים)."""
    snapshot = [
        (
            class_id,
            GymClass(
                name=gym_class.name,
                slot=gym_class.slot,
                hour=gym_class.hour,
                trainer=gym_class.trainer,
            ),
        )
        for class_id, gym_class in _classes_by_id.items()
    ]
    if len(_schedule_history) >= MAX_SCHEDULE_HISTORY:
        _schedule_history.pop(0)
    _schedule_history.append((snapshot, description))


def get_trainer_names() -> list[str]:
    """שולף את שמות כל המאמנות הקיימות במערכת לצורך הצגה בתפריט בחירה בממשק."""
    return list(_trainers.keys())


def get_trainer(name: str) -> Trainer:
    """שולף אובייקט מאמנת מלא לפי שמה.

    מעלה KeyError אם המאמנת אינה קיימת.
    """
    return _trainers[name]


def get_trainers() -> list[Trainer]:
    """שולף את רשימת כל המאמנות במערכת על כל נתוניהן."""
    return list(_trainers.values())


def set_availability(name: str, slots: list[TimeSlot]) -> None:
    """מעדכן ומחליף את כל משבצות הזמינות השבועיות של מאמנת ספציפית."""
    if name in _trainers:
        _trainers[name].availability = set(slots)
    else:
        raise KeyError(f"מאמנת בשם '{name}' אינה קיימת במערכת.")


def get_schedule() -> list[GymClass]:
    """שולף את רשימת כל השיעורים הקיימים בלוח השיעורים השבועי."""
    return list(_schedule)


def get_schedule_with_ids() -> list[tuple[int, GymClass]]:
    """שולף את כל השיעורים בלוח כזוגות של (class_id, GymClass)."""
    return list(_classes_by_id.items())


def get_class(class_id: int) -> GymClass:
    """שולף אובייקט שיעור לפי המזהה שלו. מעלה KeyError אם אינו קיים."""
    return _classes_by_id[class_id]


def set_class_trainer(class_id: int, trainer_name: str) -> None:
    """מעדכן את המאמנת המשובצת לשיעור נתון לפי מזהה השיעור."""
    if class_id not in _classes_by_id:
        raise KeyError(f"שיעור עם מזהה '{class_id}' אינו קיים במערכת.")
    if trainer_name not in _trainers:
        raise KeyError(f"מאמנת בשם '{trainer_name}' אינה קיימת במערכת.")
    current = _classes_by_id[class_id]
    _save_schedule_snapshot(
        f"בוטל שיבוץ '{trainer_name}' לשיעור '{current.name}' (מזהה {class_id}) – הוחזר ל'{current.trainer}'."
    )
    current.trainer = trainer_name


def set_class_time(class_id: int, slot: TimeSlot, hour: str) -> None:
    """מעדכן את משבצת הזמן ושעת ההתחלה של שיעור נתון לפי מזהה השיעור."""
    if class_id not in _classes_by_id:
        raise KeyError(f"שיעור עם מזהה '{class_id}' אינו קיים במערכת.")
    current = _classes_by_id[class_id]
    _save_schedule_snapshot(
        f"בוטלה העברת שיעור '{current.name}' (מזהה {class_id}) ליום {slot.day} {hour} – "
        f"הוחזר ליום {current.slot.day} {current.hour}."
    )
    current.slot = slot
    current.hour = hour


def undo_last_change() -> str:
    """משחזר את לוח השיעורים לעותק השמור האחרון ומחזיר תיאור של מה שבוטל."""
    if not _schedule_history:
        return "אין שינויים לבטל"

    snapshot, description = _schedule_history.pop()
    restored_classes = [
        (
            class_id,
            GymClass(
                name=gym_class.name,
                slot=gym_class.slot,
                hour=gym_class.hour,
                trainer=gym_class.trainer,
            ),
        )
        for class_id, gym_class in snapshot
    ]
    _schedule[:] = [gym_class for _, gym_class in restored_classes]
    _classes_by_id.clear()
    _classes_by_id.update(dict(restored_classes))
    return description
