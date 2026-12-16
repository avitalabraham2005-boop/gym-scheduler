"""סוכן AI לטיפול בהודעות ובקשות של מאמנות באמצעות הפעלת כלים (Function Calling)."""

from typing import Any

try:
    from source.llm_client import MODEL, PROVIDER, get_client
    from source.tools import TOOLS, run_tool
except ImportError:
    from llm_client import MODEL, PROVIDER, get_client
    from tools import TOOLS, run_tool

MAX_TOOL_ROUNDS: int = 5
REASONING_EFFORT: str = "none"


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


def _create_completion(client: Any, messages: list[Any], call_number: int) -> Any:
    """מבצע קריאת Chat Completions עם הכלים וההגדרות המתאימות לספק הפעיל."""
    request_kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS,
        "temperature": 0,
    }
    if PROVIDER == "openai":
        request_kwargs["reasoning_effort"] = REASONING_EFFORT

    response = client.chat.completions.create(**request_kwargs)
    _log_token_usage(response, call_number)
    return response


def handle_trainer_message(trainer_name: str, message: str) -> str:
    """מטפלת בהודעה חופשית של מאמנת, מפעילה כלים לפי הצורך ומחזירה תשובה בעברית."""
    instruction_role = "developer" if PROVIDER == "openai" else "system"
    instructions = (
        f"את עוזרת למאמנות במכון כושר. המאמנת הנוכחית היא {trainer_name}. "
        "השתמשי בכלים כדי לבצע את הבקשה שלה. ענייני בעברית, בקצרה."
    )
    messages: list[Any] = [
        {"role": instruction_role, "content": instructions},
        {"role": "user", "content": message},
    ]

    try:
        client = get_client()
        call_number = 1
        response = _create_completion(client, messages, call_number)
        assistant_message = response.choices[0].message

        if not assistant_message.tool_calls:
            print("[trainer_agent] לא נקראו כלים.")

        rounds = 0
        while assistant_message.tool_calls and rounds < MAX_TOOL_ROUNDS:
            rounds += 1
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

            call_number += 1
            response = _create_completion(client, messages, call_number)
            assistant_message = response.choices[0].message

        final_text = (assistant_message.content or "").strip()
        if not final_text:
            return "לא התקבלה תשובה מהמערכת. אנא נסי שוב."
        return final_text

    except Exception as exc:
        print(f"[trainer_agent] שגיאה בקריאה ל-LLM ({type(exc).__name__}): {exc}")
        return "אירעה שגיאה בתקשורת עם שירות ה-AI. אנא נסי שוב מאוחר יותר."
