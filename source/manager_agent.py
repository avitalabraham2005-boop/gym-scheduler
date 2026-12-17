"""סוכן AI למנהלת המכון לניהול לוח השיעורים ופתרון בעיות שיבוץ באמצעות לולאת סוכן."""

from typing import Any

try:
    from source.agent_loop import agent_loop
    from source.llm_client import PROVIDER
    from source.manager_tools import TOOLS, run_tool
except ImportError:
    from agent_loop import agent_loop
    from llm_client import PROVIDER
    from manager_tools import TOOLS, run_tool

MAX_HISTORY: int = 10

SYSTEM_INSTRUCTIONS: str = (
    "את עוזרת למנהלת מכון כושר לנהל את לוח השיעורים.\n"
    "ענייני רק כשיש לך את כל המידע הדרוש, בעברית, בקצרה ובבהירות.\n"
    "אם חסר מידע, את חייבת לקרוא לכלי כדי להשיג אותו. אל תענייני על סמך חלק מהמידע.\n"
    "מותר לקרוא לאותו כלי יותר מפעם אחת.\n"
    "לפני שינוי בלוח, בדקי מי זמינה. אם יש כמה אפשרויות טובות, שאלי את המנהלת במה לבחור.\n"
    "לפני כל שינוי בלוח (assign_trainer או move_class), הציגי למנהלת מה בדיוק את מציעה לשנות ושאלי 'לאשר?'.\n"
    "בצעי את השינוי רק אחרי שהמנהלת אישרה במפורש (למשל: כן, מאשרת, תבצעי).\n"
    "אם המנהלת לא מאשרת, הציעי חלופה אחרת או שאלי מה היא מעדיפה.\n"
    "אם כלי מחזיר error, הסבירי למנהלת את הסיבה, ונסי פתרון אחר אם יש."
)


def _normalize_history(history: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """מנרמל את היסטוריית השיחה לרשימת הודעות user ו-assistant תקנית."""
    if not history:
        return []
    normalized: list[dict[str, str]] = []
    for item in history:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "assistant") or content is None:
            continue
        if isinstance(content, list):
            content_str = "".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            )
        else:
            content_str = str(content)
        normalized.append({"role": role, "content": content_str})
    return normalized


def handle_manager_message(
    message: str,
    history: list[dict[str, Any]] | None = None,
) -> tuple[str, list[dict[str, str]]]:
    """מטפלת בהודעת המנהלת באמצעות לולאת הסוכן ומחזירה את התשובה והיסטוריית השיחה המעודכנת."""
    instruction_role = "developer" if PROVIDER == "openai" else "system"
    prior_history = _normalize_history(history)
    recent_history = prior_history[-MAX_HISTORY:]
    user_message = {"role": "user", "content": message}

    messages: list[Any] = [
        {"role": instruction_role, "content": SYSTEM_INSTRUCTIONS},
        *recent_history,
        user_message,
    ]

    try:
        reply = agent_loop(messages, TOOLS, run_tool)
        if not reply:
            reply = "לא התקבלה תשובה מהמערכת. אנא נסי שוב."
        updated_history = [
            *prior_history,
            user_message,
            {"role": "assistant", "content": reply},
        ]
        return reply, updated_history
    except Exception as exc:
        print(f"[manager_agent] שגיאה בקריאה ל-LLM ({type(exc).__name__}): {exc}")
        error_reply = "אירעה שגיאה בתקשורת עם שירות ה-AI. אנא נסי שוב מאוחר יותר."
        return error_reply, prior_history
