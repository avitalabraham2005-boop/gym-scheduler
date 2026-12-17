"""בדיקה דטרמיניסטית (ללא LLM) של זיהוי תקלות, שיבוץ מאמנת זמינה ורענון סטטוס הלוח."""

import json
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
source_dir = Path(__file__).resolve().parent
for d in (str(root_dir), str(source_dir)):
    if d not in sys.path:
        sys.path.insert(0, d)

try:
    from source import database
    from source.manager_tools import assign_trainer, find_available_trainers, get_schedule
    from source.models import TimeSlot
    from source.scheduling import problems_summary
except ImportError:
    import database
    from manager_tools import assign_trainer, find_available_trainers, get_schedule
    from models import TimeSlot
    from scheduling import problems_summary


def main() -> None:
    """מריץ תרחיש בדיקה מלא של סיכום תקלות לפני ואחרי שיבוץ מאמנת חלופית."""
    print("=== סטטוס תקלות התחלתי ===")
    print(problems_summary())

    schedule_data = get_schedule()["classes"]
    problematic = next((c for c in schedule_data if c["status"] != "תקין"), None)
    if problematic is None:
        print("\nלא נמצאו שיעורים בעייתיים בלוח.")
        return

    class_id = problematic["class_id"]
    avail_info = find_available_trainers(class_id)
    candidates = avail_info.get("available_trainers", [])

    if not candidates:
        slot = TimeSlot(problematic["day"], problematic["part"])
        for trainer in database.get_trainers():
            if problematic["class"] in trainer.classes and trainer.name != problematic["trainer"]:
                database.set_availability(trainer.name, [*trainer.availability, slot])
                break
        avail_info = find_available_trainers(class_id)
        candidates = avail_info.get("available_trainers", [])

    print(f"\nשיעור בעייתי שנמצא: מזהה {class_id} ({problematic['class']} ב{problematic['day']} {problematic['hour']})")
    print(f"מאמנות זמינות שנמצאו: {candidates}")

    chosen_trainer = candidates[0]
    assign_result = assign_trainer(class_id, chosen_trainer)

    print("\n=== סטטוס תקלות לאחר השיבוץ ===")
    print(problems_summary())
    print("\nהשיעור המעודכן:")
    print(json.dumps(assign_result["updated_class"], ensure_ascii=False))


if __name__ == "__main__":
    main()
