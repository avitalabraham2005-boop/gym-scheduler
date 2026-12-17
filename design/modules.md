# חלוקת המערכת למודולים (Module Architecture)

מסמך זה מתאר את כלל המודולים והסקריפטים הקיימים כיום בתיקייה `source/`, תוך הפרדה בין קוד דטרמיניסטי (נתונים, חוקי שיבוץ וממשק) לבין רכיבי ה-AI והסוכנים.

---

## מודולי הליבה של המערכת

* **`models.py`** – מגדיר את ישויות הנתונים הטהורות והקבועים המשותפים במערכת (`TimeSlot`, `Trainer`, `GymClass`, `DAYS`, `PARTS_OF_DAY`) כמקור אמת יחיד וללא לוגיקה עסקית.
* **`database.py`** – מנהל בזיכרון את נתוני המאמנות ולוח השיעורים עם מזהי שיעורים, כולל שמירת היסטוריה של עד 10 מצבי לוח אחרונים ותמיכה בביטול שינוי אחרון (`undo_last_change`).
* **`scheduling.py`** – מממש בקוד דטרמיניסטי את בדיקת אילוצי השיבוץ (`find_problems`), הפקת סיכום תקלות בעברית (`problems_summary`) ובניית טבלאות הלוח והזמינות לתצוגה.
* **`llm_client.py`** – מרכז את הגדרת ספק ה-LLM הפעיל (Gemini או OpenAI), יצירת לקוח ה-API (`get_client`) והגדרת החריגה הייעודית `LLMUnavailableError`.
* **`availability_llm.py`** – מפענח הודעות זמינות חופשיות באמצעות פלט מובנה עם Pydantic (`Slot`, `Availability` ו-`parse`) עם מסלול גיבוי, ומתרגם תקלות רשת, מכסה ושרת ל-`LLMUnavailableError`.
* **`availability_ai.py`** – משמש כגשר לפענוח זמינות שמפעיל תחילה את `availability_llm` ובמקרה של `LLMUnavailableError` עובר אוטומטית לפענוח דטרמיניסטי מבוסס חוקים.
* **`tools.py`** – חושף את כלי הפעולה של המאמנת (`get_trainer_availability`, `update_availability`, `get_trainer_classes`) עם בדיקות תקינות דטרמיניסטיות, סכמות `TOOLS`, מילון `NAME2FUNC` ו-`run_tool`.
* **`trainer_agent.py`** – מנהל שיחה מרובת תורות עם המאמנת (תוך שליחת עד `MAX_HISTORY=10` הודעות אחרונות), שואל שאלת הבהרה כשחסר מידע ומפעיל את הכלים ב-`tools.py`.
* **`manager_tools.py`** – חושף את כלי ניהול הלוח למנהלת (`get_schedule`, `find_available_trainers`, `assign_trainer`, `move_class`, `undo_last_change`) עם אכיפת חוקים בקוד והחזרת `remaining_problems`.
* **`agent_loop.py`** – מממש לולאת סוכן רב-שלבית כללית (`agent_loop`) המריצה כלים בסבבים תחת מגבלות דטרמיניסטיות של `MAX_TURNS=6` ו-`MAX_TOKENS=20000`.
* **`manager_agent.py`** – מנהל שיחה מרובת תורות עם מנהלת המכון מעל `agent_loop` ו-`manager_tools` (עד `MAX_HISTORY=10`), כולל דרישת אישור מפורש לפני כל שינוי בלוח.
* **`app.py`** – מממש את ממשק ה-Web ב-Gradio עם לשוניות לצ'אט מאמנות ולעוזרת המנהלת, כפתור `"↩️ בטל שינוי אחרון"` ורענון אחיד (`refresh_all`) של הטבלאות וסיכום התקלות.

---

## סקריפטי בדיקה והערכה ב-`source/`

* **`llm_check.py`** – בודק את תקינות החיבור הבסיסי והתקשורת מול ספק ה-LLM המוגדר בסביבה.
* **`check_availability.py`** – קורא את 15 דוגמאות ההערכה מתוך `design/availability_eval.md`, מריץ את `availability_ai`, מדפיס טבלת השוואה ומחשב אחוז הצלחה.
* **`check_tools.py`** – מריץ סדרת הודעות בדיקה מול `trainer_agent` עבור המאמנת נועה ומדפיס את תשובות הסוכן.
* **`check_refresh.py`** – מריץ בדיקה דטרמיניסטית ללא LLM של איתור תקלה בלוח, שיבוץ מאמנת זמינה ובדיקת התעדכנות `problems_summary`.
* **`eval_manager_agent.py`** – מאפס את נתוני המערכת ומריץ משימת הערכה בודדת של סוכן המנהלת מתוך 8 המשימות שב-`design/agent_eval.md`.

---

## מודולים מתוכננים להמשך ה-MVP

* **`feedback_ai.py`** – רכיב מתוכנן לתחקור משובי מתאמנות במנגנון RAG עבור מנהלת המכון.
