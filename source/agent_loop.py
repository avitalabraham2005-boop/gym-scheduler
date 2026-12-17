"""מנוע לולאת סוכן (Agent Loop) כללי להפעלת מודל שפה עם כלים במספר סבבים."""

from collections.abc import Callable
from typing import Any

try:
    from source.llm_client import MODEL, PROVIDER, get_client
except ImportError:
    from llm_client import MODEL, PROVIDER, get_client

REASONING_EFFORT: str = "none"
MAX_TURNS: int = 6
MAX_TOKENS: int = 20000
LIMIT_REACHED_MESSAGE: str = (
    "לא הצלחתי להשלים את הבקשה. נסי לנסח אותה אחרת או לפרק אותה לשלבים."
)


def _extract_and_log_tokens(response: Any, cumulative_tokens: int) -> int:
    """מדפיס את צריכת הטוקנים של הסבב הנוכחי ומחזיר את כמות הטוקנים של הקריאה."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0

    input_tokens = usage.prompt_tokens or 0
    output_tokens = usage.completion_tokens or 0
    turn_tokens = usage.total_tokens or (input_tokens + output_tokens)
    details = getattr(usage, "prompt_tokens_details", None)
    cached_tokens = (getattr(details, "cached_tokens", 0) if details else 0) or 0
    new_total = cumulative_tokens + turn_tokens
    print(
        f"[agent_loop] טוקנים בסבב: input={input_tokens}, output={output_tokens}, "
        f"cached={cached_tokens}, turn_total={turn_tokens} | מצטבר: {new_total}/{MAX_TOKENS}"
    )
    return turn_tokens


def agent_loop(
    messages: list[Any],
    tools: list[dict[str, Any]],
    run_tool: Callable[[str, str], str],
) -> str:
    """מריצה לולאת סוכן תחת מגבלות דטרמיניסטיות של מספר סבבים וכמות טוקנים."""
    client = get_client()
    turn = 0
    tokens = 0

    while turn < MAX_TURNS and tokens < MAX_TOKENS:
        turn += 1
        print(f"=== Turn {turn} ===")

        request_kwargs: dict[str, Any] = {
            "model": MODEL,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0,
        }
        if PROVIDER == "openai":
            request_kwargs["reasoning_effort"] = REASONING_EFFORT

        response = client.chat.completions.create(**request_kwargs)
        tokens += _extract_and_log_tokens(response, tokens)

        assistant_message = response.choices[0].message
        if not assistant_message.tool_calls:
            print("[agent_loop] לא נקראו כלים – מחזיר תשובה סופית.")
            return (assistant_message.content or "").strip()

        messages.append(assistant_message)
        for tool_call in assistant_message.tool_calls:
            tool_name = tool_call.function.name
            tool_args = tool_call.function.arguments
            print(f"[agent_loop] הפעלת כלי: {tool_name} | ארגומנטים: {tool_args}")
            tool_output = run_tool(tool_name, tool_args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_output,
                }
            )

    if tokens >= MAX_TOKENS and turn >= MAX_TURNS:
        print(
            f"[agent_loop] עצירה: הופעלו שתי המגבלות – "
            f"MAX_TURNS ({turn}/{MAX_TURNS}) ו-MAX_TOKENS ({tokens}/{MAX_TOKENS})."
        )
    elif tokens >= MAX_TOKENS:
        print(f"[agent_loop] עצירה: הופעלה מגבלת MAX_TOKENS ({tokens}/{MAX_TOKENS}).")
    else:
        print(f"[agent_loop] עצירה: הופעלה מגבלת MAX_TURNS ({turn}/{MAX_TURNS}).")

    return LIMIT_REACHED_MESSAGE
