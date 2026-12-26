"""שכבת ממשק המשתמש (Gradio) ותזמור האירועים עבור תרחיש 1.

מודול זה מחליף את ממשק הטרמינל בממשק Web מודרני מבוסס Gradio:
- בחירת מאמנת מתפריט נפתח (Dropdown)
- הזנת הודעת זמינות בשפה חופשית (Textbox)
- כפתור עדכון זמינות
- הצגת טבלת הזמינות הנוכחית של המאמנת
- הצגת לוח השיעורים השבועי עם סימון תקלות וקונפליקטים
- תמיכה מלאה בכיווניות מימין לשמאל (RTL) עבור עברית
"""

import sys
from pathlib import Path
import gradio as gr

# הוספת נתיב השורש ונתיב source ל-sys.path לתמיכה בכל דרכי ההרצה
root_dir = Path(__file__).resolve().parent.parent
source_dir = Path(__file__).resolve().parent
for d in (str(root_dir), str(source_dir)):
    if d not in sys.path:
        sys.path.insert(0, d)

try:
    from source import database, manager_agent, rag_draft, rag_store, scheduling, trainer_agent
    from source.models import DAYS
except ImportError:
    import database
    import manager_agent
    import rag_draft
    import rag_store
    import scheduling
    import trainer_agent
    from models import DAYS

SCHEDULE_HEADERS: list[str] = ["יום", "שעה", "שיעור", "מאמנת", "סטטוס"]
AVAILABILITY_HEADERS: list[str] = ["חלק ביום"] + DAYS

CSS: str = """
.gradio-container {
    direction: rtl !important;
    text-align: right !important;
    font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}
th, td {
    text-align: right !important;
}
"""


def show_trainer(name: str) -> list[list[str]]:
    """שולף ומחזיר את טבלת הזמינות הנוכחית של המאמנת שנבחרה בתפריט."""
    trainer = database.get_trainer(name)
    return scheduling.availability_table(trainer.availability)


def refresh_all(name: str | None = None) -> tuple[list[list[str]], str, list[list[str]]]:
    """מחזירה את הלוח השבועי המעודכן, סיכום התקלות וטבלת הזמינות של המאמנת שנבחרה."""
    trainer_names = database.get_trainer_names()
    selected_name = name if name in trainer_names else (trainer_names[0] if trainer_names else "")
    schedule_data = database.get_schedule()
    trainers_data = database.get_trainers()
    sched_table = scheduling.schedule_table(schedule_data, trainers_data)
    summary = scheduling.problems_summary(schedule_data, trainers_data)
    avail_table = show_trainer(selected_name) if selected_name else []
    return sched_table, summary, avail_table


def switch_trainer() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """מאפס את חלון הצ'אט והיסטוריית השיחה בעת החלפת מאמנת בתפריט."""
    return [], []


def on_tab_select() -> None:
    """נקודת טריגר למעבר בין לשוניות לפני הפעלת רענון כללי."""
    return None


def send_message(
    name: str,
    message: str,
    history: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[dict[str, str]], str]:
    """שולח הודעה לסוכן המאמנות עם היסטוריית השיחה ומעדכן את הצ'אט וה-State."""
    current_history = list(history) if history else []
    if not message or not message.strip():
        return current_history, current_history, ""

    reply, updated_history = trainer_agent.handle_trainer_message(name, message, current_history)
    if len(updated_history) == len(current_history):
        chat_display = [
            *updated_history,
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
    else:
        chat_display = updated_history

    return chat_display, updated_history, ""


def send_manager_message(
    message: str,
    history: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[dict[str, str]], str]:
    """שולח הודעה לסוכן המנהלת עם היסטוריית השיחה ומעדכן את הצ'אט וה-State."""
    current_history = list(history) if history else []
    if not message or not message.strip():
        return current_history, current_history, ""

    reply, updated_history = manager_agent.handle_manager_message(message, current_history)
    if len(updated_history) == len(current_history):
        chat_display = [
            *updated_history,
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
    else:
        chat_display = updated_history

    return chat_display, updated_history, ""


def undo_manager_change(
    history: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """מבטל את השינוי האחרון בלוח ומעדכן את חלון הצ'אט של המנהלת בפרטי הביטול."""
    current_history = list(history) if history else []
    undo_result = database.undo_last_change()
    updated_history = [
        *current_history,
        {"role": "user", "content": "↩️ בטל שינוי אחרון"},
        {"role": "assistant", "content": undo_result},
    ]
    return updated_history, updated_history


def create_rag_draft(trainer: str, incoming_message: str) -> tuple[str, str]:
    """מייצר טיוטת תשובה למנהלת על בסיס הודעת המאמנת ומציג הודעה ידידותית אם ה-LLM לא זמין."""
    if not incoming_message or not incoming_message.strip():
        return "", "יש להזין הודעה של המאמנת לפני יצירת טיוטה."

    try:
        draft = rag_draft.draft_reply(trainer, incoming_message.strip())
        return draft, ""
    except (rag_draft.LLMUnavailableError, rag_store.llm_client.LLMUnavailableError):
        return (
            "",
            "⚠️ שירות ה-AI אינו זמין כרגע ליצירת טיוטה. אנא נסי שוב בעוד רגע או נסחי תשובה ידנית.",
        )


def send_rag_reply(
    trainer: str,
    incoming_message: str,
    edited_reply: str,
) -> tuple[str, str, str]:
    """שומר את השיחה והתשובה הערוכה במאגר, מציג אישור ומנקה את תיבות הטקסט."""
    if not incoming_message or not incoming_message.strip() or not edited_reply or not edited_reply.strip():
        return (
            incoming_message,
            edited_reply,
            "יש להזין הודעת מאמנת וטיוטת תשובה לפני השליחה.",
        )

    try:
        rag_store.add_conversation(
            trainer=trainer,
            trainer_message=incoming_message.strip(),
            manager_reply=edited_reply.strip(),
        )
    except (rag_draft.LLMUnavailableError, rag_store.llm_client.LLMUnavailableError):
        return (
            incoming_message,
            edited_reply,
            "⚠️ שירות ה-AI אינו זמין כרגע לשמירת השיחה במאגר. אנא נסי שוב בעוד רגע.",
        )

    return "", "", "✅ נשלח ונשמר במאגר"


def create_app() -> gr.Blocks:
    """בונה ומגדיר את ממשק המשתמש הגרפי (Gradio Blocks) בעברית (RTL)."""
    with gr.Blocks(title="מערכת שיבוץ למכון כושר") as demo:
        # הזרקת סגנון RTL ישיר לדף
        gr.HTML(f"<style>{CSS}</style>")

        gr.Markdown("# 🏋️‍♀️ מערכת ניהול ושיבוץ חכמה למכון כושר")
        gr.Markdown("גרסת MVP – עדכון זמינות מאמנות בשפה טבעית ובדיקת לוח שיעורים שבועי.")

        history_state = gr.State([])
        manager_history_state = gr.State([])

        with gr.Tabs():
            with gr.Tab("מאמנות") as trainers_tab:
                with gr.Row():
                    with gr.Column(scale=1):
                        gr.Markdown("### צ'אט עם עוזרת ה-AI")
                        trainer_name = gr.Dropdown(
                            choices=database.get_trainer_names(),
                            value=database.get_trainer_names()[0] if database.get_trainer_names() else None,
                            label="בחירת מאמנת",
                            interactive=True,
                        )
                        chatbot = gr.Chatbot(label="שיחה", value=[])
                        message = gr.Textbox(
                            label="הודעה",
                            placeholder="כתבי הודעה (למשל: זמינה ברביעי בבוקר, מתי אני זמינה?, אילו שיעורים יש לי?)",
                            rtl=True,
                            lines=2,
                        )
                        send_button = gr.Button("שליחה", variant="primary")

                    with gr.Column(scale=1):
                        gr.Markdown("### הזמינות השבועית הנוכחית")
                        default_trainer = database.get_trainer_names()[0] if database.get_trainer_names() else "נועה"
                        availability = gr.Dataframe(
                            headers=AVAILABILITY_HEADERS,
                            value=show_trainer(default_trainer),
                            interactive=False,
                            label="טבלת זמינות (V = זמינה, - = לא זמינה)",
                        )

            with gr.Tab("עוזרת למנהלת") as manager_tab:
                gr.Markdown("### ניהול לוח השיעורים עם עוזרת ה-AI")
                manager_chatbot = gr.Chatbot(label="שיחה", value=[])
                manager_message = gr.Textbox(
                    label="הודעה",
                    placeholder="כתבי בקשה (למשל: אילו בעיות יש בלוח השיעורים?, טפלי בשיעורים הבעייתיים)",
                    rtl=True,
                    lines=2,
                )
                with gr.Row():
                    manager_send_button = gr.Button("שליחה", variant="primary")
                    undo_button = gr.Button("↩️ בטל שינוי אחרון")

            with gr.Tab("הודעות מאמנות") as messages_tab:
                gr.Markdown("### מענה להודעות מאמנות בעזרת טיוטת AI (RAG)")
                msg_trainer_name = gr.Dropdown(
                    choices=database.get_trainer_names(),
                    value=database.get_trainer_names()[0] if database.get_trainer_names() else None,
                    label="בחירת מאמנת",
                    interactive=True,
                )
                trainer_incoming_message = gr.Textbox(
                    label="הודעה של המאמנת",
                    placeholder="כתבי את הודעת המאמנת (למשל: קמתי עם חום ולא אוכל להגיע לשיעור הערב)...",
                    rtl=True,
                    lines=3,
                )
                create_draft_button = gr.Button("✍️ צרי טיוטה", variant="secondary")
                draft_reply_box = gr.Textbox(
                    label="טיוטת תשובה למנהלת (ניתנת לעריכה)",
                    placeholder="הטיוטה שתנוסח תופיע כאן ותוכלי לערוך אותה לפני השליחה...",
                    rtl=True,
                    lines=4,
                    interactive=True,
                )
                send_reply_button = gr.Button("📤 שלחי", variant="primary")
                rag_status = gr.Markdown(value="")

        gr.Markdown("### 📅 לוח השיעורים השבועי וסטטוס תקלות")
        schedule = gr.Dataframe(
            headers=SCHEDULE_HEADERS,
            value=scheduling.schedule_table(database.get_schedule(), database.get_trainers()),
            interactive=False,
            label="לוח השיעורים השבועי (כולל התרעות על קונפליקטים ואי-זמינות)",
        )
        gr.Markdown("### סטטוס תקלות")
        problems_status = gr.Markdown(
            value=scheduling.problems_summary(),
            line_breaks=True,
        )

        refresh_outputs = [schedule, problems_status, availability]

        # חיבורי אירועים (Event Wiring) עם רענון אחיד דרך .then(refresh_all)
        trainer_name.change(
            fn=switch_trainer,
            outputs=[chatbot, history_state],
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        send_button.click(
            fn=send_message,
            inputs=[trainer_name, message, history_state],
            outputs=[chatbot, history_state, message],
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        message.submit(
            fn=send_message,
            inputs=[trainer_name, message, history_state],
            outputs=[chatbot, history_state, message],
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        manager_send_button.click(
            fn=send_manager_message,
            inputs=[manager_message, manager_history_state],
            outputs=[manager_chatbot, manager_history_state, manager_message],
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        manager_message.submit(
            fn=send_manager_message,
            inputs=[manager_message, manager_history_state],
            outputs=[manager_chatbot, manager_history_state, manager_message],
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        undo_button.click(
            fn=undo_manager_change,
            inputs=manager_history_state,
            outputs=[manager_chatbot, manager_history_state],
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        trainers_tab.select(
            fn=on_tab_select,
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        manager_tab.select(
            fn=on_tab_select,
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )
        create_draft_button.click(
            fn=create_rag_draft,
            inputs=[msg_trainer_name, trainer_incoming_message],
            outputs=[draft_reply_box, rag_status],
        )
        send_reply_button.click(
            fn=send_rag_reply,
            inputs=[msg_trainer_name, trainer_incoming_message, draft_reply_box],
            outputs=[trainer_incoming_message, draft_reply_box, rag_status],
        )
        messages_tab.select(
            fn=on_tab_select,
        ).then(
            fn=refresh_all,
            inputs=trainer_name,
            outputs=refresh_outputs,
        )

    return demo


def main() -> None:
    """הפעלת שרת ה-Web של Gradio."""
    demo = create_app()
    demo.launch(css=CSS)


if __name__ == "__main__":
    main()
