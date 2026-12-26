"""סקריפט הערכה לשלב האחזור (Retrieval בלבד, ללא קריאה ל-LLM) של מנגנון ה-RAG."""

from dataclasses import dataclass
import sys

try:
    import rag_store
except ModuleNotFoundError:
    from source import rag_store  # type: ignore[no-redef]

TOP_K: int = 3


@dataclass(frozen=True)
class EvalCase:
    """מקרה בדיקה יחיד להערכת איכות האחזור."""

    index: int
    message: str
    expected_ids: list[str]


EVAL_CASES: list[EvalCase] = [
    EvalCase(
        index=1,
        message="היי, המיזוג בסטודיו לא מוציא אוויר קר בכלל והמתאמנות מתלוננות שמחניק בשיעור.",
        expected_ids=["11"],
    ),
    EvalCase(
        index=2,
        message="נתקעתי בעומס תנועה כבד בדרך למכון, אכנס לאולם באיחור של עשר דקות לשיעור הערב.",
        expected_ids=["3", "24"],
    ),
    EvalCase(
        index=3,
        message="היי, אני רוצה לצאת לחופשה של כמה ימים בצפון בעוד שבועיים, מעדכנת אותך מראש כדי שניערך.",
        expected_ids=["27", "6", "13"],
    ),
    EvalCase(
        index=4,
        message="יש תקלה במערכת השמע באולם, החיבור האלחוטי לטלפון מתנתק כל הזמן באמצע השירים.",
        expected_ids=["18"],
    ),
    EvalCase(
        index=5,
        message="יש לי ילד חולה בבית היום ולכן לא אוכל להגיע להעביר את המשמרת שלי.",
        expected_ids=["8", "22", "41"],
    ),
    EvalCase(
        index=6,
        message="הבן שלי פיתח חום גבוה והזעיקו אותי מהמסגרת שלו, אהיה חייבת לבטל את ההגעה שלי היום.",
        expected_ids=["8", "22", "41"],
    ),
    EvalCase(
        index=7,
        message="תיאמתי עם מיכל שהיא תיקח במקומי את אימון הבוקר מחר בגלל סידור אישי, מאשרת לנו?",
        expected_ids=["2", "9"],
    ),
    EvalCase(
        index=8,
        message="קבעו לי מועד מיוחד למבחן בלימודים שנופל על משמרת הבוקר שלי, יש מישהי שיכולה להחליף אותי?",
        expected_ids=["30", "9"],
    ),
    EvalCase(
        index=9,
        message="היי, מתי תלוש השכר של החודש הקודם עולה למערכת והאם רואה החשבון כבר הפיק טופס 106?",
        expected_ids=[],
    ),
    EvalCase(
        index=10,
        message="אפשר להביא מחר צלם וידאו חיצוני שיצלם אותי לתוכן שיווקי באינסטגרם הפרטי שלי בזמן השיעור?",
        expected_ids=[],
    ),
]


def run_eval() -> None:
    """מריץ אחזור בלבד לכל הודעת בדיקה, מדפיס תוצאות ומרחקים ומחשב אחוז הצלחה."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    collection = rag_store.get_collection()
    total_in_store = collection.count()
    if total_in_store == 0:
        total_in_store = rag_store.offline_stage()

    n_results = min(TOP_K, total_in_store)
    hits = 0
    evaluable_count = 0

    for case in EVAL_CASES:
        results = collection.query(
            query_texts=[case.message],
            n_results=n_results,
            include=["distances"],
        )
        retrieved_ids = [str(cid) for cid in (results.get("ids") or [[]])[0]]
        distances = [float(d) for d in (results.get("distances") or [[]])[0]]

        pairs_str = ", ".join(
            f"id={cid} (distance={dist:.4f})"
            for cid, dist in zip(retrieved_ids, distances)
        )

        print(f"[{case.index}] הודעה: {case.message}")
        print(f"    התקבלו: {pairs_str}")

        if case.expected_ids:
            evaluable_count += 1
            is_hit = any(exp_id in retrieved_ids for exp_id in case.expected_ids)
            if is_hit:
                hits += 1
            hit_label = "כן" if is_hit else "לא"
            expected_str = ", ".join(case.expected_ids)
            print(f"    צפוי: [{expected_str}] | נמצא ב-{TOP_K} הראשונים: {hit_label}")
        else:
            print("    צפוי: ללא שיחה רלוונטית במאגר | בדיקת שאילתה מחוץ לתחום (מרחקים בלבד)")
        print("-" * 70)

    success_pct = (hits / evaluable_count * 100.0) if evaluable_count else 0.0
    print(f"אחוז הצלחה באחזור (Top-{TOP_K}): {hits}/{evaluable_count} ({success_pct:.1f}%)")


if __name__ == "__main__":
    run_eval()
