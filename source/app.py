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
    from source import database, manager_agent, scheduling, trainer_agent
    from source.models import DAYS
except ImportError:
    import database
    import manager_agent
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


def switch_trainer(name: str) -> tuple[list[list[str]], list[dict[str, str]], list[dict[str, str]]]:
    """מרענן את טבלת הזמינות ומאפס את היסטוריית השיחה בעת החלפת מאמנת בתפריט."""
    return show_trainer(name), [], []


def send_message(
    name: str,
    message: str,
    history: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[dict[str, str]], str, list[list[str]], list[list[str]]]:
    """שולח הודעה לסוכן עם היסטוריית השיחה, מעדכן את הצ'אט וה-State ומרענן את הטבלאות."""
    current_history = list(history) if history else []
    if not message or not message.strip():
        trainer = database.get_trainer(name)
        avail_table = scheduling.availability_table(trainer.availability)
        sched_table = scheduling.schedule_table(database.get_schedule(), database.get_trainers())
        return current_history, current_history, "", avail_table, sched_table

    reply, updated_history = trainer_agent.handle_trainer_message(name, message, current_history)
    if len(updated_history) == len(current_history):
        chat_display = [
            *updated_history,
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
    else:
        chat_display = updated_history

    trainer = database.get_trainer(name)
    avail_table = scheduling.availability_table(trainer.availability)
    sched_table = scheduling.schedule_table(database.get_schedule(), database.get_trainers())
    return chat_display, updated_history, "", avail_table, sched_table


def send_manager_message(
    message: str,
    history: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[dict[str, str]], str, list[list[str]]]:
    """שולח הודעה לסוכן המנהלת עם היסטוריית השיחה, מעדכן את הצ'אט וה-State ומרענן את הלוח השבועי."""
    current_history = list(history) if history else []
    if not message or not message.strip():
        sched_table = scheduling.schedule_table(database.get_schedule(), database.get_trainers())
        return current_history, current_history, "", sched_table

    reply, updated_history = manager_agent.handle_manager_message(message, current_history)
    if len(updated_history) == len(current_history):
        chat_display = [
            *updated_history,
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
    else:
        chat_display = updated_history

    sched_table = scheduling.schedule_table(database.get_schedule(), database.get_trainers())
    return chat_display, updated_history, "", sched_table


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
            with gr.Tab("מאמנות"):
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

            with gr.Tab("עוזרת למנהלת"):
                gr.Markdown("### ניהול לוח השיעורים עם עוזרת ה-AI")
                manager_chatbot = gr.Chatbot(label="שיחה", value=[])
                manager_message = gr.Textbox(
                    label="הודעה",
                    placeholder="כתבי בקשה (למשל: אילו בעיות יש בלוח השיעורים?, טפלי בשיעורים הבעייתיים)",
                    rtl=True,
                    lines=2,
                )
                manager_send_button = gr.Button("שליחה", variant="primary")

        gr.Markdown("### 📅 לוח השיעורים השבועי וסטטוס תקלות")
        schedule = gr.Dataframe(
            headers=SCHEDULE_HEADERS,
            value=scheduling.schedule_table(database.get_schedule(), database.get_trainers()),
            interactive=False,
            label="לוח השיעורים השבועי (כולל התרעות על קונפליקטים ואי-זמינות)",
        )

        # חיבורי אירועים (Event Wiring)
        trainer_name.change(
            fn=switch_trainer,
            inputs=trainer_name,
            outputs=[availability, chatbot, history_state],
        )
        send_button.click(
            fn=send_message,
            inputs=[trainer_name, message, history_state],
            outputs=[chatbot, history_state, message, availability, schedule],
        )
        message.submit(
            fn=send_message,
            inputs=[trainer_name, message, history_state],
            outputs=[chatbot, history_state, message, availability, schedule],
        )
        manager_send_button.click(
            fn=send_manager_message,
            inputs=[manager_message, manager_history_state],
            outputs=[manager_chatbot, manager_history_state, manager_message, schedule],
        )
        manager_message.submit(
            fn=send_manager_message,
            inputs=[manager_message, manager_history_state],
            outputs=[manager_chatbot, manager_history_state, manager_message, schedule],
        )

    return demo


def main() -> None:
    """הפעלת שרת ה-Web של Gradio."""
    demo = create_app()
    demo.launch(css=CSS)


if __name__ == "__main__":
    main()
