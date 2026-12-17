"""הגדרת כלים (Tools / Function Calling) עבור סוכן ה-AI במערכת השיבוץ.

מודול זה חושף פונקציות מעטפת בטוחות מעל שכבת הנתונים (database) ומנוע השיבוץ (scheduling),
מגדיר את סכמות הכלים בפורמט Chat Completions, ומספק מנגנון הרצה דינמי לפי שם כלי.
"""

from collections.abc import Callable
import json
from typing import Any

try:
    from source import database, scheduling
    from source.models import DAYS, PARTS_OF_DAY, TimeSlot
except ImportError:
    import database
    import scheduling
    from models import DAYS, PARTS_OF_DAY, TimeSlot


def _sort_slots(slots: set[TimeSlot] | list[TimeSlot]) -> list[TimeSlot]:
    """ממיין משבצות זמן לפי סדר ימות השבוע וחלקי היום."""
    return sorted(
        slots,
        key=lambda s: (
            DAYS.index(s.day) if s.day in DAYS else 99,
            PARTS_OF_DAY.index(s.part) if s.part in PARTS_OF_DAY else 99,
        ),
    )


def _get_trainer_or_error(trainer_name: Any) -> tuple[Any, dict[str, Any] | None]:
    """שולף אובייקט מאמנת לפי שם, או מחזיר מילון שגיאה אם השם אינו תקין/אינו קיים."""
    if not isinstance(trainer_name, str) or not trainer_name.strip():
        return None, {"error": "שם המאמנת חייב להיות מחרוזת לא ריקה."}
    try:
        trainer = database.get_trainer(trainer_name.strip())
        return trainer, None
    except KeyError:
        existing = ", ".join(database.get_trainer_names())
        return None, {
            "error": f"המאמנת '{trainer_name}' לא קיימת במערכת. מאמנות קיימות: {existing}."
        }


def get_trainer_availability(trainer_name: str) -> dict[str, Any]:
    """מחזירה את הזמינות הנוכחית של המאמנת כמילון."""
    trainer, err = _get_trainer_or_error(trainer_name)
    if err is not None:
        return err

    sorted_slots = _sort_slots(trainer.availability)
    return {
        "trainer_name": trainer.name,
        "availability": [{"day": s.day, "part": s.part} for s in sorted_slots],
    }


def update_availability(trainer_name: str, slots: list[dict[str, str]]) -> dict[str, Any]:
    """מעדכנת את משבצות הזמינות של המאמנת ומחזירה את הזמינות המעודכנת והתנגשויות שיבוץ."""
    trainer, err = _get_trainer_or_error(trainer_name)
    if err is not None:
        return err

    if not isinstance(slots, list):
        return {"error": "הפרמטר 'slots' חייב להיות רשימה של אובייקטים עם 'day' ו-'part'."}

    validated_slots: list[TimeSlot] = []
    seen: set[TimeSlot] = set()
    for item in slots:
        if not isinstance(item, dict):
            return {"error": "כל איבר ב-'slots' חייב להיות אובייקט עם השדות 'day' ו-'part'."}

        day = item.get("day")
        part = item.get("part")

        if not isinstance(day, str) or day not in DAYS:
            return {
                "error": f"יום לא תקין: '{day}'. ימים חוקיים: {', '.join(DAYS)}."
            }
        if not isinstance(part, str) or part not in PARTS_OF_DAY:
            return {
                "error": f"חלק יום לא תקין: '{part}'. ערכים חוקיים: {', '.join(PARTS_OF_DAY)}."
            }

        slot = TimeSlot(day=day, part=part)
        if slot not in seen:
            seen.add(slot)
            validated_slots.append(slot)

    database.set_availability(trainer.name, validated_slots)
    updated_trainer = database.get_trainer(trainer.name)
    sorted_slots = _sort_slots(updated_trainer.availability)

    id_and_classes = database.get_schedule_with_ids()
    schedule = [gym_class for _, gym_class in id_and_classes]
    trainers = database.get_trainers()
    problems = scheduling.find_problems(schedule, trainers)

    ordered_indices = sorted(
        range(len(id_and_classes)),
        key=lambda i: (
            DAYS.index(schedule[i].slot.day) if schedule[i].slot.day in DAYS else 99,
            schedule[i].hour,
            id_and_classes[i][0],
        ),
    )

    updated_classes = [
        {
            "class_id": id_and_classes[i][0],
            "name": schedule[i].name,
            "day": schedule[i].slot.day,
            "part": schedule[i].slot.part,
            "hour": schedule[i].hour,
            "trainer": schedule[i].trainer,
            "status": problems.get(i, "תקין"),
        }
        for i in ordered_indices
        if schedule[i].trainer == updated_trainer.name
    ]

    conflicts = [
        {
            "name": item["name"],
            "day": item["day"],
            "part": item["part"],
            "hour": item["hour"],
            "status": item["status"],
        }
        for item in updated_classes
        if item["status"] == "המאמנת לא זמינה בזמן הזה"
        or TimeSlot(item["day"], item["part"]) not in updated_trainer.availability
        and item["status"] != "תקין"
    ]

    remaining_problems = [
        {
            "class_id": id_and_classes[i][0],
            "day": schedule[i].slot.day,
            "part": schedule[i].slot.part,
            "hour": schedule[i].hour,
            "class": schedule[i].name,
            "trainer": schedule[i].trainer,
            "problem": problems[i],
        }
        for i in ordered_indices
        if i in problems
    ]

    return {
        "trainer_name": updated_trainer.name,
        "updated": True,
        "availability": [{"day": s.day, "part": s.part} for s in sorted_slots],
        "updated_classes": updated_classes,
        "conflicts": conflicts,
        "remaining_problems": remaining_problems,
    }


def get_trainer_classes(trainer_name: str) -> dict[str, Any]:
    """מחזירה את השיעורים של המאמנת בלוח השיעורים יחד עם הסטטוס של כל שיעור."""
    trainer, err = _get_trainer_or_error(trainer_name)
    if err is not None:
        return err

    schedule = database.get_schedule()
    trainers = database.get_trainers()
    problems = scheduling.find_problems(schedule, trainers)

    trainer_indices = [
        i for i, gym_class in enumerate(schedule) if gym_class.trainer == trainer.name
    ]
    trainer_indices.sort(
        key=lambda i: (
            DAYS.index(schedule[i].slot.day) if schedule[i].slot.day in DAYS else 99,
            schedule[i].hour,
        )
    )

    classes = [
        {
            "name": schedule[i].name,
            "day": schedule[i].slot.day,
            "part": schedule[i].slot.part,
            "hour": schedule[i].hour,
            "status": problems.get(i, "תקין"),
        }
        for i in trainer_indices
    ]
    return {
        "trainer_name": trainer.name,
        "classes": classes,
    }


TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_trainer_availability",
            "description": "מחזירה את משבצות הזמינות השבועית הנוכחיות של מאמנת לפי שמה.",
            "parameters": {
                "type": "object",
                "properties": {
                    "trainer_name": {
                        "type": "string",
                        "description": "שם המאמנת במערכת.",
                    },
                },
                "required": ["trainer_name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_availability",
            "description": (
                "מעדכנת ומחליפה את משבצות הזמינות השבועית של מאמנת. "
                "מקבלת את שם המאמנת ורשימה מלאה של משבצות הזמן שבהן היא זמינה "
                "(רשימה ריקה אם אינה זמינה כלל השבוע)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "trainer_name": {
                        "type": "string",
                        "description": "שם המאמנת במערכת.",
                    },
                    "slots": {
                        "type": "array",
                        "description": "רשימת משבצות הזמן החדשות שבהן המאמנת זמינה לאמן.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "day": {
                                    "type": "string",
                                    "enum": list(DAYS),
                                    "description": "יום בשבוע.",
                                },
                                "part": {
                                    "type": "string",
                                    "enum": list(PARTS_OF_DAY),
                                    "description": "חלק ביום (בוקר: 06-12, צהריים: 12-17, ערב: 17-22).",
                                },
                            },
                            "required": ["day", "part"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["trainer_name", "slots"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_trainer_classes",
            "description": (
                "מחזירה את כל השיעורים של המאמנת בלוח השיעורים השבועי, "
                "כולל הסטטוס של כל שיעור ('תקין' או פירוט בעיית השיבוץ/אי-זמינות)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "trainer_name": {
                        "type": "string",
                        "description": "שם המאמנת במערכת.",
                    },
                },
                "required": ["trainer_name"],
                "additionalProperties": False,
            },
        },
    },
]

NAME2FUNC: dict[str, Callable[..., dict[str, Any]]] = {
    "get_trainer_availability": get_trainer_availability,
    "update_availability": update_availability,
    "get_trainer_classes": get_trainer_classes,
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
    except Exception as exc:
        result = {"error": f"שגיאה בהרצת הכלי '{name}': {exc}"}

    return json.dumps(result, ensure_ascii=False)
