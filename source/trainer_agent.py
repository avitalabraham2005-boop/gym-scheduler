"""סוכן AI לטיפול בהודעות ובקשות של מאמנות באמצעות הפעלת כלים (Function Calling)."""

from typing import Any

try:
    from source.llm_client import MODEL, PROVIDER, get_client
    from source.tools import TOOLS, run_tool
except ImportError:
    from llm_client import MODEL, PROVIDER, get_client
    from tools import TOOLS, run_tool

MAX_HISTORY: int = 10
REASONING_EFFORT: str = "none"
CLARIFICATION_RULE: str = (
    "אם חסר מידע כדי לבצע את הבקשה (למשל חלק יום בלי יום), "
    "שאלי את המאמנת שאלה קצרה אחת ואל תקראי לכלי. כשהמידע שלם, בצעי את הפעולה."
)


def _build_first_instructions(trainer_name: str) -> str:
    """בונה את הוראות המערכת לקריאה הראשונה (בחירת כלי או שאלת הבהרה)."""
    return (
        f"המאמנת הנוכחית היא {trainer_name}. "
        f"השתמשי בכלי המתאים לבקשה של המאמנת. {CLARIFICATION_RULE}"
    )


def _build_second_instructions(trainer_name: str) -> str:
    """בונה את הוראות המערכת לקריאה השנייה (ניסוח תשובה סופית בעברית)."""
    return (
        f"את עוזרת למאמנות במכון כושר. המאמנת הנוכחית היא {trainer_name}. "
        "ענייני בעברית, בקצרה."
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


def _log_token_usage(response: Any, call_number: int) -> None:
    """מדפיס לטרמינל את נתוני צריכת הטוקנים של קריאת LLM בודדת."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return

    input_tokens = usage.prompt_tokens or 0
    output_tokens = usage.completion_tokens or 0
    total_tokens = usage.total_tokens or (input_tokens + output_tokens)
    details = getattr(usage, "prompt_tokens_details", None)
    cached_tokens = (getattr(details, "cached_tokens", 0) if details else 0) or 0
    print(
        f"[trainer_agent] קריאה #{call_number} - טוקנים: "
        f"input={input_tokens}, output={output_tokens}, "
        f"cached={cached_tokens}, total={total_tokens}"
    )


def _create_first_completion(client: Any, messages: list[Any]) -> Any:
    """מבצע את הקריאה הראשונה ל-LLM (בחירת כלי או שאלת הבהרה עם tool_choice='auto')."""
    request_kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": "auto",
        "temperature": 0,
    }
    if PROVIDER == "openai":
        request_kwargs["reasoning_effort"] = REASONING_EFFORT
        request_kwargs["parallel_tool_calls"] = False

    response = client.chat.completions.create(**request_kwargs)
    _log_token_usage(response, call_number=1)
    return response


def _create_final_completion(client: Any, messages: list[Any]) -> Any:
    """מבצע את הקריאה השנייה ל-LLM לניסוח התשובה הסופית בעברית מתוך תוצאת הכלי."""
    request_kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": "none",
        "temperature": 0,
    }
    if PROVIDER == "openai":
        request_kwargs["reasoning_effort"] = REASONING_EFFORT

    response = client.chat.completions.create(**request_kwargs)
    _log_token_usage(response, call_number=2)
    return response


def handle_trainer_message(
    trainer_name: str,
    message: str,
    history: list[dict[str, Any]] | None = None,
) -> tuple[str, list[dict[str, str]]]:
    """מטפלת בהודעה של מאמנת בשיחה מרובת תורות ומחזירה את התשובה והיסטוריית השיחה המעודכנת."""
    instruction_role = "developer" if PROVIDER == "openai" else "system"
    prior_history = _normalize_history(history)
    recent_history = prior_history[-MAX_HISTORY:]
    user_message = {"role": "user", "content": message}

    messages: list[Any] = [
        {"role": instruction_role, "content": _build_first_instructions(trainer_name)},
        *recent_history,
        user_message,
    ]

    try:
        client = get_client()
        first_response = _create_first_completion(client, messages)
        assistant_message = first_response.choices[0].message

        if not assistant_message.tool_calls:
            print("[trainer_agent] לא נקראו כלים (תשובה ישירה / שאלת הבהרה).")
            reply = (assistant_message.content or "").strip()
            if not reply:
                reply = "לא התקבלה תשובה מהמערכת. אנא נסי שוב."
            updated_history = [
                *prior_history,
                user_message,
                {"role": "assistant", "content": reply},
            ]
            return reply, updated_history

        messages.append(assistant_message)
        for tool_call in assistant_message.tool_calls:
            tool_name = tool_call.function.name
            tool_args = tool_call.function.arguments
            print(f"[trainer_agent] הפעלת כלי: {tool_name} | ארגומנטים: {tool_args}")
            tool_output = run_tool(tool_name, tool_args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_output,
                }
            )

        messages[0] = {
            "role": instruction_role,
            "content": _build_second_instructions(trainer_name),
        }
        final_response = _create_final_completion(client, messages)
        final_message = final_response.choices[0].message

        final_text = (final_message.content or "").strip()
        if not final_text:
            final_text = "לא התקבלה תשובה מהמערכת. אנא נסי שוב."

        updated_history = [
            *prior_history,
            user_message,
            {"role": "assistant", "content": final_text},
        ]
        return final_text, updated_history

    except Exception as exc:
        print(f"[trainer_agent] שגיאה בקריאה ל-LLM ({type(exc).__name__}): {exc}")
        error_reply = "אירעה שגיאה בתקשורת עם שירות ה-AI. אנא נסי שוב מאוחר יותר."
        return error_reply, prior_history
