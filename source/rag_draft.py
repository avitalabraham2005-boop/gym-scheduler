"""ניסוח טיוטת תשובה למנהלת (שלב ה-Online של מנגנון ה-RAG)."""

try:
    import llm_client
except ModuleNotFoundError:
    from source import llm_client  # type: ignore[no-redef]

try:
    import rag_store
except ModuleNotFoundError:
    from source import rag_store  # type: ignore[no-redef]

Chunk = rag_store.Chunk
LLMUnavailableError = llm_client.LLMUnavailableError

N_SEARCH_RESULTS: int = 3

SYSTEM_INSTRUCTIONS: str = (
    "את מנסחת טיוטת תשובה בשם מנהלת מכון כושר למאמנת. "
    "השתמשי בשיחות הקודמות רק כדוגמה לסגנון ולמדיניות.\n"
    "אם השיחות לא רלוונטיות להודעה, כתבי טיוטה כללית וקצרה והוסיפי בסוף: "
    "[לבדיקת המנהלת]. עני בעברית, בקצרה."
)


def retrieve_chunks(
    message: str, n_results: int = N_SEARCH_RESULTS
) -> list[Chunk]:
    """מאחזר את השיחות הדומות ביותר מהאוסף ומדפיס לטרמינל כל מקטע עם המרחק שלו."""
    try:
        collection = rag_store.get_collection()
        total_count = collection.count()
        if total_count == 0:
            return []

        actual_n = min(n_results, total_count)
        results = collection.query(
            query_texts=[message],
            n_results=actual_n,
            include=["documents", "metadatas", "distances"],
        )
    except LLMUnavailableError:
        raise
    except Exception as exc:
        raise LLMUnavailableError(
            f"שגיאה באחזור שיחות דומות ממאגר ה-RAG: {exc}"
        ) from exc

    ids = (results.get("ids") or [[]])[0]
    documents = (results.get("documents") or [[]])[0]
    metadatas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]

    chunks: list[Chunk] = []
    for idx, chunk_id in enumerate(ids):
        text = documents[idx] if idx < len(documents) and documents[idx] is not None else ""
        meta = metadatas[idx] if idx < len(metadatas) and metadatas[idx] is not None else {}
        dist = (
            float(distances[idx])
            if idx < len(distances) and distances[idx] is not None
            else None
        )
        chunk = Chunk(
            id=str(chunk_id),
            text=text,
            metadata=dict(meta),
            distance=dist,
        )
        chunks.append(chunk)
        dist_str = f"{chunk.distance:.4f}" if chunk.distance is not None else "N/A"
        print(f"[RAG {idx + 1}] id={chunk.id} | distance={dist_str} | {chunk.text}")

    return chunks


def compute_augmented_context(
    message: str, chunks: list[Chunk], trainer_name: str = ""
) -> list[dict[str, str]]:
    """בונה את מערך ההודעות ל-LLM הכולל הוראות מערכת, שיחות דומות והודעת המאמנת."""
    instruction_role = "developer" if llm_client.PROVIDER == "openai" else "system"

    if chunks:
        similar_conversations = "\n---\n".join(chunk.text for chunk in chunks)
    else:
        similar_conversations = "לא נמצאו שיחות דומות במאגר."

    trainer_header = (
        f"הודעת המאמנת ({trainer_name}):" if trainer_name else "הודעת המאמנת:"
    )
    user_content = (
        f"שיחות קודמות ממאגר המכון:\n{similar_conversations}\n\n"
        f"{trainer_header}\n{message}"
    )

    return [
        {"role": instruction_role, "content": SYSTEM_INSTRUCTIONS},
        {"role": "user", "content": user_content},
    ]


def generate_answer(messages: list[dict[str, str]]) -> str:
    """קורא ל-LLM עם temperature=0 ומחזיר את טיוטת התשובה שנוסחה."""
    try:
        client = llm_client.get_client()
        response = client.chat.completions.create(
            model=llm_client.MODEL,
            messages=messages,  # type: ignore[arg-type]
            temperature=0,
        )
        content = response.choices[0].message.content if response.choices else None
        return (content or "").strip()
    except LLMUnavailableError:
        raise
    except Exception as exc:
        raise LLMUnavailableError(
            f"שגיאה ביצירת טיוטת תשובה מול שירות ה-LLM: {exc}"
        ) from exc


def draft_reply(trainer_name: str, message: str) -> str:
    """מייצר טיוטת תשובה למנהלת על בסיס הודעת המאמנת ושיחות דומות מהמאגר."""
    chunks = retrieve_chunks(message)
    messages = compute_augmented_context(message, chunks, trainer_name=trainer_name)
    return generate_answer(messages)
