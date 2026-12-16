"""סוכן AI לטיפול בהודעות ובקשות של מאמנות באמצעות הפעלת כלים (Function Calling)."""

from typing import Any

try:
    from source.llm_client import MODEL, PROVIDER, get_client
    from source.tools import TOOLS, run_tool
except ImportError:
    from llm_client import MODEL, PROVIDER, get_client
    from tools import TOOLS, run_tool

REASONING_EFFORT: str = "none"
FIRST_CALL_INSTRUCTIONS: str = "השתמשי בכלי המתאים לבקשה של המאמנת."
SECOND_CALL_INSTRUCTIONS: str = "את עוזרת למאמנות במכון כושר. ענייני בעברית, בקצרה."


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
    """מבצע את הקריאה הראשונה ל-LLM לבחירת כלי (סיווג הבקשה וחילוץ ארגומנטים)."""
    request_kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": "required",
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


def handle_trainer_message(trainer_name: str, message: str) -> str:
    """מטפלת בהודעה חופשית של מאמנת: מסווגת לכלי המתאים, מריצה אותו ומחזירה תשובה בעברית."""
    instruction_role = "developer" if PROVIDER == "openai" else "system"
    messages: list[Any] = [
        {"role": instruction_role, "content": FIRST_CALL_INSTRUCTIONS},
        {"role": "user", "content": f"המאמנת: {trainer_name}\nבקשה: {message}"},
    ]

    try:
        client = get_client()
        first_response = _create_first_completion(client, messages)
        assistant_message = first_response.choices[0].message

        if not assistant_message.tool_calls:
            print("[trainer_agent] לא נקראו כלים.")
            final_text = (assistant_message.content or "").strip()
            return final_text or "לא התקבלה תשובה מהמערכת. אנא נסי שוב."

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

        messages[0] = {"role": instruction_role, "content": SECOND_CALL_INSTRUCTIONS}
        final_response = _create_final_completion(client, messages)
        final_message = final_response.choices[0].message

        final_text = (final_message.content or "").strip()
        if not final_text:
            return "לא התקבלה תשובה מהמערכת. אנא נסי שוב."
        return final_text

    except Exception as exc:
        print(f"[trainer_agent] שגיאה בקריאה ל-LLM ({type(exc).__name__}): {exc}")
        return "אירעה שגיאה בתקשורת עם שירות ה-AI. אנא נסי שוב מאוחר יותר."
