"""הגדרת כלים (Tools / Function Calling) עבור סוכן המנהלת במערכת השיבוץ.

לכל כלי תחום אחריות יחיד ומוגדר היטב, תוצאה קצרה ומובנית, ובדיקות תקינות
המבוצעות בקוד דטרמיניסטי לפני כל שינוי בלוח השיעורים.
"""

from collections.abc import Callable
import json
import re
from typing import Any

try:
    from source import database, rag_store, scheduling
    from source.models import DAYS, PARTS_OF_DAY, TimeSlot
except ImportError:
    import database
    import rag_store
    import scheduling
    from models import DAYS, PARTS_OF_DAY, TimeSlot

_HOUR_RE = re.compile(r"^(\d|[01]\d|2[0-3]):([0-5]\d)$")


def _get_class_or_error(class_id: Any) -> tuple[int | None, Any, dict[str, Any] | None]:
    """מאמת מזהה שיעור ושולף את השיעור המתאים, או מחזיר מילון שגיאה."""
    if isinstance(class_id, bool) or not isinstance(class_id, int):
        return None, None, {"error": "מזהה השיעור (class_id) חייב להיות מספר שלם."}
    try:
        gym_class = database.get_class(class_id)
        return class_id, gym_class, None
    except KeyError:
        return None, None, {"error": f"שיעור עם מזהה {class_id} לא קיים במערכת."}


def _is_trainer_busy_elsewhere(
    trainer_name: str,
    day: str,
    hour: str,
    exclude_class_id: int,
) -> tuple[bool, int | None, str | None]:
    """בודק אם המאמנת משובצת לשיעור אחר באותו יום ובאותה שעה."""
    for other_id, other_class in database.get_schedule_with_ids():
        if (
            other_id != exclude_class_id
            and other_class.trainer == trainer_name
            and other_class.slot.day == day
            and other_class.hour == hour
        ):
            return True, other_id, other_class.name
    return False, None, None


def _collect_schedule_state() -> tuple[dict[int, str], list[dict[str, Any]]]:
    """מחשב לכל מזהה שיעור את הסטטוס שלו ומחזיר גם את רשימת התקלות שנותרו בלוח."""
    id_and_classes = database.get_schedule_with_ids()
    schedule = [gym_class for _, gym_class in id_and_classes]
    trainers = database.get_trainers()
    problems = scheduling.find_problems(schedule, trainers)

    status_by_id: dict[int, str] = {
        id_and_classes[i][0]: problems.get(i, "תקין")
        for i in range(len(id_and_classes))
    }

    problem_indices = sorted(
        problems.keys(),
        key=lambda i: (
            DAYS.index(id_and_classes[i][1].slot.day)
            if id_and_classes[i][1].slot.day in DAYS
            else 99,
            id_and_classes[i][1].hour,
            id_and_classes[i][0],
        ),
    )
    remaining_problems = [
        {
            "class_id": id_and_classes[i][0],
            "day": id_and_classes[i][1].slot.day,
            "part": id_and_classes[i][1].slot.part,
            "hour": id_and_classes[i][1].hour,
            "class": id_and_classes[i][1].name,
            "trainer": id_and_classes[i][1].trainer,
            "problem": problems[i],
        }
        for i in problem_indices
    ]
    return status_by_id, remaining_problems


def get_schedule() -> dict[str, Any]:
    """מחזירה את כל השיעורים בלוח השבועי כולל מזהה וסטטוס תקינות לכל שיעור."""
    id_and_classes = database.get_schedule_with_ids()
    schedule = [gym_class for _, gym_class in id_and_classes]
    trainers = database.get_trainers()
    problems = scheduling.find_problems(schedule, trainers)

    ordered_indices = sorted(
        range(len(id_and_classes)),
        key=lambda i: (
            DAYS.index(id_and_classes[i][1].slot.day)
            if id_and_classes[i][1].slot.day in DAYS
            else 99,
            id_and_classes[i][1].hour,
            id_and_classes[i][0],
        ),
    )

    return {
        "classes": [
            {
                "class_id": id_and_classes[i][0],
                "day": id_and_classes[i][1].slot.day,
                "part": id_and_classes[i][1].slot.part,
                "hour": id_and_classes[i][1].hour,
                "class": id_and_classes[i][1].name,
                "trainer": id_and_classes[i][1].trainer,
                "status": problems.get(i, "תקין"),
            }
            for i in ordered_indices
        ]
    }


def find_available_trainers(class_id: int) -> dict[str, Any]:
    """מאתרת את המאמנות המוסמכות, הזמינות והפנויות עבור שיעור נתון."""
    valid_id, gym_class, err = _get_class_or_error(class_id)
    if err is not None or valid_id is None:
        return err or {"error": "מזהה שיעור לא תקין."}

    available_trainers: list[str] = []
    for trainer in database.get_trainers():
        if gym_class.name not in trainer.classes:
            continue
        if gym_class.slot not in trainer.availability:
            continue
        busy, _, _ = _is_trainer_busy_elsewhere(
            trainer.name,
            gym_class.slot.day,
            gym_class.hour,
            exclude_class_id=valid_id,
        )
        if not busy:
            available_trainers.append(trainer.name)

    return {
        "class_id": valid_id,
        "class": gym_class.name,
        "day": gym_class.slot.day,
        "part": gym_class.slot.part,
        "hour": gym_class.hour,
        "available_trainers": available_trainers,
    }


def assign_trainer(class_id: int, trainer_name: str) -> dict[str, Any]:
    """משבצת מאמנת לשיעור לאחר בדיקת הסמכה, זמינות והיעדר כפל שיבוץ."""
    valid_id, gym_class, err = _get_class_or_error(class_id)
    if err is not None or valid_id is None:
        return err or {"error": "מזהה שיעור לא תקין."}

    if not isinstance(trainer_name, str) or not trainer_name.strip():
        return {"error": "שם המאמנת חייב להיות מחרוזת לא ריקה."}

    try:
        trainer = database.get_trainer(trainer_name.strip())
    except KeyError:
        existing = ", ".join(database.get_trainer_names())
        return {
            "error": f"המאמנת '{trainer_name}' לא קיימת במערכת. מאמנות קיימות: {existing}."
        }

    if gym_class.name not in trainer.classes:
        return {
            "error": f"המאמנת {trainer.name} אינה מעבירה שיעור מסוג '{gym_class.name}'."
        }

    if gym_class.slot not in trainer.availability:
        return {
            "error": (
                f"המאמנת {trainer.name} אינה זמינה ביום {gym_class.slot.day} "
                f"ב{gym_class.slot.part}."
            )
        }

    busy, other_id, other_name = _is_trainer_busy_elsewhere(
        trainer.name,
        gym_class.slot.day,
        gym_class.hour,
        exclude_class_id=valid_id,
    )
    if busy:
        return {
            "error": (
                f"המאמנת {trainer.name} כבר משובצת לשיעור אחר "
                f"('{other_name}', מזהה {other_id}) ביום {gym_class.slot.day} בשעה {gym_class.hour}."
            )
        }

    database.set_class_trainer(valid_id, trainer.name)
    status_by_id, remaining_problems = _collect_schedule_state()
    return {
        "updated": True,
        "updated_class": {
            "class_id": valid_id,
            "day": gym_class.slot.day,
            "part": gym_class.slot.part,
            "hour": gym_class.hour,
            "class": gym_class.name,
            "trainer": gym_class.trainer,
            "status": status_by_id.get(valid_id, "תקין"),
        },
        "remaining_problems": remaining_problems,
    }


def move_class(class_id: int, day: str, part: str, hour: str) -> dict[str, Any]:
    """מעבירה שיעור למועד חדש לאחר בדיקה שהמאמנת המשובצת זמינה ופנויה במועד החדש."""
    valid_id, gym_class, err = _get_class_or_error(class_id)
    if err is not None or valid_id is None:
        return err or {"error": "מזהה שיעור לא תקין."}

    if not isinstance(day, str) or day not in DAYS:
        return {"error": f"יום לא תקין: '{day}'. ימים חוקיים: {', '.join(DAYS)}."}

    if not isinstance(part, str) or part not in PARTS_OF_DAY:
        return {
            "error": f"חלק יום לא תקין: '{part}'. ערכים חוקיים: {', '.join(PARTS_OF_DAY)}."
        }

    if not isinstance(hour, str) or not hour.strip():
        return {"error": "השעה (hour) חייבת להיות מחרוזת בפורמט HH:MM."}

    match = _HOUR_RE.fullmatch(hour.strip())
    if not match:
        return {
            "error": f"שעה לא תקינה: '{hour}'. יש להזין שעה בפורמט HH:MM (למשל '10:00')."
        }
    normalized_hour = f"{int(match.group(1)):02d}:{match.group(2)}"

    try:
        trainer = database.get_trainer(gym_class.trainer)
    except KeyError:
        return {"error": f"המאמנת המשובצת '{gym_class.trainer}' אינה קיימת במערכת."}

    new_slot = TimeSlot(day=day, part=part)
    if new_slot not in trainer.availability:
        return {
            "error": (
                f"לא ניתן להעביר את השיעור: המאמנת {trainer.name} אינה זמינה "
                f"ביום {day} ב{part}."
            )
        }

    busy, other_id, other_name = _is_trainer_busy_elsewhere(
        trainer.name,
        day,
        normalized_hour,
        exclude_class_id=valid_id,
    )
    if busy:
        return {
            "error": (
                f"לא ניתן להעביר את השיעור: המאמנת {trainer.name} כבר משובצת "
                f"לשיעור '{other_name}' (מזהה {other_id}) ביום {day} בשעה {normalized_hour}."
            )
        }

    database.set_class_time(valid_id, new_slot, normalized_hour)
    status_by_id, remaining_problems = _collect_schedule_state()
    return {
        "updated": True,
        "updated_class": {
            "class_id": valid_id,
            "day": gym_class.slot.day,
            "part": gym_class.slot.part,
            "hour": gym_class.hour,
            "class": gym_class.name,
            "trainer": gym_class.trainer,
            "status": status_by_id.get(valid_id, "תקין"),
        },
        "remaining_problems": remaining_problems,
    }


def undo_last_change() -> dict[str, Any]:
    """מבטל את השינוי האחרון בלוח השיעורים ומחזיר את תיאור הביטול והתקלות שנותרו."""
    message = database.undo_last_change()
    _, remaining_problems = _collect_schedule_state()
    return {
        "undone": message != "אין שינויים לבטל",
        "message": message,
        "remaining_problems": remaining_problems,
    }


def search_past_conversations(query: str) -> dict[str, Any]:
    """מחפשת באוסף השיחות ומחזירה את 3 השיחות הדומות ביותר (טקסט וקטגוריה)."""
    if not isinstance(query, str) or not query.strip():
        return {"error": "ביטוי החיפוש (query) חייב להיות מחרוזת לא ריקה."}

    clean_query = query.strip()
    try:
        collection = rag_store.get_collection()
        total_count = collection.count()
        if total_count == 0:
            return {"conversations": []}

        results = collection.query(
            query_texts=[clean_query],
            n_results=min(3, total_count),
            include=["documents", "metadatas"],
        )
    except Exception as exc:
        return {"error": f"שגיאה בחיפוש בשיחות קודמות: {exc}"}

    documents = (results.get("documents") or [[]])[0]
    metadatas = (results.get("metadatas") or [[]])[0]

    conversations: list[dict[str, str]] = []
    for idx, doc in enumerate(documents):
        meta = metadatas[idx] if idx < len(metadatas) and metadatas[idx] is not None else {}
        conversations.append(
            {
                "text": doc or "",
                "category": str(meta.get("category", "")),
            }
        )

    return {"conversations": conversations}


TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_schedule",
            "description": (
                "מחזירה את כל השיעורים בלוח השבועי, כולל מזהה שיעור, יום, חלק יום, "
                "שעה, סוג השיעור, המאמנת המשובצת וסטטוס התקינות שלו."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_available_trainers",
            "description": (
                "מחזירה את רשימת המאמנות המתאימות והפנויות לשיבוץ עבור שיעור נתון "
                "(מעבירות את סוג השיעור, זמינות במשבצת הזמן שלו ואינן תפוסות בשיעור אחר באותה שעה)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "class_id": {
                        "type": "integer",
                        "description": "מזהה השיעור בלוח.",
                    },
                },
                "required": ["class_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "assign_trainer",
            "description": (
                "משבצת מאמנת לשיעור נתון אם היא מעבירה את סוג השיעור, זמינה בזמן שלו "
                "ולא תפוסה בשעה זו; אחרת מחזירה שגיאה עם הסיבה."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "class_id": {
                        "type": "integer",
                        "description": "מזהה השיעור בלוח.",
                    },
                    "trainer_name": {
                        "type": "string",
                        "description": "שם המאמנת לשיבוץ.",
                    },
                },
                "required": ["class_id", "trainer_name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_class",
            "description": (
                "מעבירה שיעור ליום, חלק יום ושעה חדשים אם המאמנת המשובצת אליו זמינה "
                "ופנויה במועד החדש; אחרת מחזירה שגיאה."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "class_id": {
                        "type": "integer",
                        "description": "מזהה השיעור בלוח.",
                    },
                    "day": {
                        "type": "string",
                        "enum": list(DAYS),
                        "description": "יום השיעור החדש.",
                    },
                    "part": {
                        "type": "string",
                        "enum": list(PARTS_OF_DAY),
                        "description": "חלק היום החדש (בוקר: 06-12, צהריים: 12-17, ערב: 17-22).",
                    },
                    "hour": {
                        "type": "string",
                        "description": "שעת התחלה חדשה בפורמט HH:MM (למשל '10:00').",
                    },
                },
                "required": ["class_id", "day", "part", "hour"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "undo_last_change",
            "description": "מבטל את השינוי האחרון בלוח ומחזיר את המצב הקודם",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_past_conversations",
            "description": "חיפוש בשיחות קודמות בין מאמנות למנהלת.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "ביטוי חיפוש שעומד בפני עצמו, שמתאר בדיוק איזה מידע חסר. "
                            "למשל: איך המנהלת עונה לבקשות חופשה"
                        ),
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
]

NAME2FUNC: dict[str, Callable[..., dict[str, Any]]] = {
    "get_schedule": get_schedule,
    "find_available_trainers": find_available_trainers,
    "assign_trainer": assign_trainer,
    "move_class": move_class,
    "undo_last_change": undo_last_change,
    "search_past_conversations": search_past_conversations,
}


def run_tool(name: str, arguments_json: str) -> str:
    """מריצה כלי לפי שמו ומחרוזת JSON של ארגומנטים, ומחזירה את התוצאה כמחרוזת JSON."""
    func = NAME2FUNC.get(name)
    if func is None:
        return json.dumps({"error": f"כלי לא קיים: '{name}'."}, ensure_ascii=False)

    try:
        args = json.loads(arguments_json) if arguments_json and arguments_json.strip() else {}
    except (json.JSONDecodeError, TypeError) as exc:
        return json.dumps(
            {"error": f"ארגומנטים לא תקינים (JSON שגוי): {exc}"},
            ensure_ascii=False,
        )

    if not isinstance(args, dict):
        return json.dumps(
            {"error": "הארגומנטים לכלי חייבים להיות אובייקט JSON."},
            ensure_ascii=False,
        )

    try:
        result = func(**args)
    except TypeError as exc:
        result = {"error": f"ארגומנטים שגויים לכלי '{name}': {exc}"}
    except Exception as exc:
        result = {"error": f"שגיאה בהרצת הכלי '{name}': {exc}"}

    return json.dumps(result, ensure_ascii=False)
