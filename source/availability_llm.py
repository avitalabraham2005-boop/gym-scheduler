"""רכיב LLM לפענוח זמינות מאמנות בשפה טבעית עם פלט מובנה (Pydantic Structured Outputs)."""

import json
from typing import Any, Literal
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    BadRequestError,
    InternalServerError,
    RateLimitError,
)
from pydantic import BaseModel

try:
    from source.llm_client import MODEL, PROVIDER, LLMUnavailableError, get_client
    from source.models import DAYS, PARTS_OF_DAY, TimeSlot
except ImportError:
    from llm_client import MODEL, PROVIDER, LLMUnavailableError, get_client
    from models import DAYS, PARTS_OF_DAY, TimeSlot


class Slot(BaseModel):
    """משבצת זמן בודדת בפלט המובנה של המודל."""

    day: Literal["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי"]
    part: Literal["בוקר", "צהריים", "ערב"]


class Availability(BaseModel):
    """רשימת משבצות הזמינות שחולצו מהודעת המאמנת."""

    slots: list[Slot]


DEVELOPER_INSTRUCTIONS: str = f"""אתה רכיב AI במערכת ניהול ושיבוץ למכון כושר.

המשימה:
לפענח הודעות זמינות בעברית חופשית שנכתבו על ידי מאמנות, ולחלץ מהן את משבצות הזמן שבהן המאמנת זמינה לאמן.

רשימת הימים התקינים (ראשון עד שישי):
{', '.join(DAYS)}

חלקי היום וטווחי השעות שלהם:
- בוקר: 06-12
- צהריים: 12-17
- ערב: 17-22

כללים:
1. יום בלי ציון חלק יום משמעותו כל היום – יש לכלול עבורו את כל שלושת חלקי היום (בוקר, צהריים, ערב).
2. ביטויי החרגה כגון "חוץ מ..." או "למעט..." מוציאים את הימים או חלקי היום שהוחרגו מתוך הטווח שצוין (למשל "כל השבוע" פירושו ראשון עד שישי בכל חלקי היום, ללא המשבצות שהוחרגו).
3. אם מצוינת שעה, יש לשייך אותה לחלק היום המתאים (בוקר 06-12, צהריים 12-17, ערב 17-22).
4. אם אין זמינות בהודעה (או שההודעה אינה מתארת זמינות), יש להחזיר רשימת משבצות ריקה.
5. ביטוי כמו 'רק בערבים' או 'רק בבקרים' חל על כל הימים שהוזכרו.
"""

_LEGACY_JSON_FORMAT_SUFFIX: str = """
פורמט פלט:
החזר JSON תקין בלבד (ללא טקסט נוסף וללא סימני Markdown), כרשימה של אובייקטים שכל אחד מהם מכיל את השדות "day" ו-"part" בלבד:
[{"day": "<יום>", "part": "<חלק_ביום>"}]
"""

_EXAMPLE_PAIRS: list[tuple[str, list[dict[str, str]]]] = [
    (
        "זמינה ברביעי בבוקר ושלישי בערב",
        [
            {"day": "רביעי", "part": "בוקר"},
            {"day": "שלישי", "part": "ערב"},
        ],
    ),
    (
        "בשבוע הבא פנויה רק בראשון ושני בערב",
        [
            {"day": "ראשון", "part": "בוקר"},
            {"day": "ראשון", "part": "צהריים"},
            {"day": "ראשון", "part": "ערב"},
            {"day": "שני", "part": "ערב"},
        ],
    ),
    (
        "זמינה כל השבוע בבוקר חוץ משני ושישי",
        [
            {"day": "ראשון", "part": "בוקר"},
            {"day": "שלישי", "part": "בוקר"},
            {"day": "רביעי", "part": "בוקר"},
            {"day": "חמישי", "part": "בוקר"},
        ],
    ),
    (
        "כל השבוע חוץ מראשון, רק בבקרים",
        [
            {"day": "שני", "part": "בוקר"},
            {"day": "שלישי", "part": "בוקר"},
            {"day": "רביעי", "part": "בוקר"},
            {"day": "חמישי", "part": "בוקר"},
            {"day": "שישי", "part": "בוקר"},
        ],
    ),
    (
        "השבוע אני בחופשה ולא זמינה בכלל",
        [],
    ),
]

FEW_SHOT_EXAMPLES: list[dict[str, str]] = [
    msg
    for user_text, slots_data in _EXAMPLE_PAIRS
    for msg in (
        {"role": "user", "content": user_text},
        {
            "role": "assistant",
            "content": json.dumps({"slots": slots_data}, ensure_ascii=False),
        },
    )
]

_LEGACY_FEW_SHOT_EXAMPLES: list[dict[str, str]] = [
    msg
    for user_text, slots_data in _EXAMPLE_PAIRS
    for msg in (
        {"role": "user", "content": user_text},
        {
            "role": "assistant",
            "content": json.dumps(slots_data, ensure_ascii=False),
        },
    )
]


def _log_usage(response: Any) -> None:
    """מדפיס לטרמינל את צריכת הטוקנים של הקריאה."""
    usage = getattr(response, "usage", None)
    if usage is not None:
        input_tokens = usage.prompt_tokens or 0
        output_tokens = usage.completion_tokens or 0
        details = getattr(usage, "prompt_tokens_details", None)
        cached_tokens = (getattr(details, "cached_tokens", 0) if details else 0) or 0
        print(
            f"[availability_llm] tokens - input: {input_tokens}, "
            f"output: {output_tokens}, cached: {cached_tokens}"
        )


def _deduplicate_slots(raw_items: list[tuple[str, str]]) -> list[TimeSlot]:
    """ממיר זוגות (יום, חלק יום) לרשימת TimeSlot ייחודית ותקינה תוך שמירה על הסדר."""
    slots: list[TimeSlot] = []
    seen: set[TimeSlot] = set()
    for day, part in raw_items:
        if day in DAYS and part in PARTS_OF_DAY:
            slot = TimeSlot(day=day, part=part)
            if slot not in seen:
                seen.add(slot)
                slots.append(slot)
    return slots


def _parse_json_list(content: str) -> list[object]:
    """מנקה גדרות קוד במידת הצורך ומפענח את תשובת המודל כרשימת JSON (למסלול גיבוי)."""
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    data = json.loads(cleaned)
    if not isinstance(data, list):
        raise ValueError("Expected JSON list of slot objects from LLM")
    return data


def _call_with_availability_guard(api_call: Any, **kwargs: Any) -> Any:
    """מבצע קריאה ל-LLM ומתרגם תקלות רשת, מכסה או שרת ל-LLMUnavailableError ללא פרטי ספק."""
    try:
        return api_call(**kwargs)
    except (APITimeoutError, APIConnectionError):
        raise LLMUnavailableError("שירות ה-LLM אינו זמין כעת עקב תקלת רשת.") from None
    except RateLimitError:
        raise LLMUnavailableError("שירות ה-LLM אינו זמין כעת עקב מיצוי מכסה.") from None
    except InternalServerError:
        raise LLMUnavailableError("שירות ה-LLM אינו זמין כעת עקב שגיאת שרת.") from None
    except APIStatusError as exc:
        if exc.status_code == 429 or exc.status_code >= 500:
            raise LLMUnavailableError("שירות ה-LLM אינו זמין כעת עקב תקלה זמנית בשירות.") from None
        raise


def _parse_structured(client: Any, instruction_role: str, user_text: str) -> list[TimeSlot]:
    """מפענח זמינות באמצעות פלט מובנה (client.chat.completions.parse + Pydantic)."""
    messages = [
        {"role": instruction_role, "content": DEVELOPER_INSTRUCTIONS},
        *FEW_SHOT_EXAMPLES,
        {"role": "user", "content": user_text},
    ]
    request_kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "response_format": Availability,
        "temperature": 0,
    }
    if PROVIDER == "openai":
        request_kwargs["seed"] = 42

    response = _call_with_availability_guard(
        client.chat.completions.parse,
        **request_kwargs,
    )
    _log_usage(response)

    parsed: Availability | None = response.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("No parsed Availability object returned from LLM")

    return _deduplicate_slots([(slot.day, slot.part) for slot in parsed.slots])


def _parse_legacy_fallback(client: Any, instruction_role: str, user_text: str) -> list[TimeSlot]:
    """מסלול גיבוי: מפענח זמינות באמצעות בקשת JSON בטקסט הפרומפט (create רגיל)."""
    messages = [
        {
            "role": instruction_role,
            "content": DEVELOPER_INSTRUCTIONS + _LEGACY_JSON_FORMAT_SUFFIX,
        },
        *_LEGACY_FEW_SHOT_EXAMPLES,
        {"role": "user", "content": user_text},
    ]
    request_kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0,
    }
    if PROVIDER == "openai":
        request_kwargs["seed"] = 42

    response = _call_with_availability_guard(
        client.chat.completions.create,
        **request_kwargs,
    )
    _log_usage(response)

    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("Empty response content from LLM")

    raw_slots = _parse_json_list(content)
    pairs: list[tuple[str, str]] = []
    for item in raw_slots:
        if not isinstance(item, dict):
            raise ValueError(f"Expected object in JSON list, got {type(item).__name__}")
        day = item.get("day")
        part = item.get("part")
        if isinstance(day, str) and isinstance(part, str):
            pairs.append((day, part))
    return _deduplicate_slots(pairs)


def parse_availability(message: str) -> list[TimeSlot]:
    """מפענח הודעת טקסט חופשית של מאמנת לרשימת משבצות זמן (TimeSlot) באמצעות קריאה ל-LLM."""
    if not message or not message.strip():
        return []

    client = get_client()
    instruction_role = "developer" if PROVIDER == "openai" else "system"
    cleaned_message = message.strip()

    try:
        return _parse_structured(client, instruction_role, cleaned_message)
    except BadRequestError:
        print("[availability_llm] פלט מובנה (parse) לא נתמך בספק הנוכחי – עובר לגישת הגיבוי")
        return _parse_legacy_fallback(client, instruction_role, cleaned_message)
