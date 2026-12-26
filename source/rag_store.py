"""ניהול מאגר ה-RAG של שיחות עבר בין מאמנות למנהלת באמצעות ChromaDB ו-Gemini."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings
from openai import OpenAI

try:
    from chromadb.utils.embedding_functions import register_embedding_function
except ImportError:
    register_embedding_function = None  # type: ignore[assignment]

try:
    import llm_client
except ModuleNotFoundError:
    from source import llm_client  # type: ignore[no-redef]

CHROMA_DB_PATH: str = "chroma_db"
COLLECTION_NAME: str = "conversations"
DEFAULT_CONVERSATIONS_PATH: Path = (
    Path(__file__).resolve().parent.parent / "data" / "conversations.json"
)
DEFAULT_EMBEDDING_MODEL: str = "gemini-embedding-001"
_EMBED_BATCH_SIZE: int = 50

_selected_embedding_model: str | None = None


@dataclass
class Chunk:
    """ייצוג של מקטע שיחה בודד במאגר ה-RAG."""

    id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    distance: float | None = None


def _get_gemini_client() -> OpenAI:
    """מחזיר לקוח המוגדר מול שירות Gemini דרך הגדרות llm_client."""
    if llm_client.PROVIDER == "gemini":
        return llm_client.get_client()
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        return OpenAI(api_key=gemini_key, base_url=llm_client.GEMINI_BASE_URL)
    return llm_client.get_client()


def get_embedding_model(client: OpenAI | None = None) -> str:
    """בוחר ומחזיר מודל הטמעה (embedding) זמין של Gemini מתוך רשימת המודלים."""
    global _selected_embedding_model
    if _selected_embedding_model is not None:
        return _selected_embedding_model

    active_client = client or _get_gemini_client()
    try:
        available_models = [
            m.id.removeprefix("models/")
            for m in active_client.models.list()
            if getattr(m, "id", None) and "embedding" in m.id.lower()
        ]
        if DEFAULT_EMBEDDING_MODEL in available_models:
            _selected_embedding_model = DEFAULT_EMBEDDING_MODEL
            return _selected_embedding_model
        for model_id in available_models:
            if model_id.startswith("gemini") and "embedding" in model_id:
                _selected_embedding_model = model_id
                return _selected_embedding_model
        if available_models:
            _selected_embedding_model = available_models[0]
            return _selected_embedding_model
    except Exception:
        pass

    _selected_embedding_model = DEFAULT_EMBEDDING_MODEL
    return _selected_embedding_model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """ממיר רשימת טקסטים לווקטורי הטמעה באמצעות מודל ה-embedding של Gemini."""
    if not texts:
        return []

    try:
        client = _get_gemini_client()
        model_name = get_embedding_model(client)
        all_embeddings: list[list[float]] = []
        for start in range(0, len(texts), _EMBED_BATCH_SIZE):
            batch = texts[start : start + _EMBED_BATCH_SIZE]
            response = client.embeddings.create(model=model_name, input=batch)
            all_embeddings.extend(item.embedding for item in response.data)
        return all_embeddings
    except Exception as exc:
        raise llm_client.LLMUnavailableError(
            f"שגיאה ביצירת הטמעות מול שירות ה-LLM: {exc}"
        ) from exc


class GeminiEmbeddingFunction(EmbeddingFunction):
    """פונקציית הטמעה מותאמת ל-ChromaDB המבוססת על מודל ה-embedding של Gemini."""

    def __init__(self) -> None:
        pass

    @staticmethod
    def name() -> str:
        return "gemini_embedding"

    def get_config(self) -> dict[str, Any]:
        return {}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> "GeminiEmbeddingFunction":
        return GeminiEmbeddingFunction()

    def __call__(self, input: Documents) -> Embeddings:
        return embed_texts(list(input))

    def embed_query(self, input: Documents) -> Embeddings:
        return self.__call__(input)


if register_embedding_function is not None:
    try:
        register_embedding_function(GeminiEmbeddingFunction)
    except ValueError:
        pass


def get_chroma_client(path: str = CHROMA_DB_PATH) -> chromadb.ClientAPI:
    """יוצר ומחזיר לקוח ChromaDB מתמיד השומר את הנתונים בתיקייה chroma_db."""
    return chromadb.PersistentClient(path=path)


def get_collection(client: chromadb.ClientAPI | None = None) -> chromadb.Collection:
    """מחזיר או יוצר את אוסף השיחות 'conversations' עם פונקציית ההטמעה של Gemini."""
    active_client = client or get_chroma_client()
    return active_client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=GeminiEmbeddingFunction(),
    )


def load_chunks(path: str | Path = DEFAULT_CONVERSATIONS_PATH) -> list[Chunk]:
    """טוען את קובץ השיחות וממיר כל שיחה למקטע (Chunk) יחיד עם מטא-נתונים."""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as f:
        conversations: list[dict[str, Any]] = json.load(f)

    chunks: list[Chunk] = []
    for conv in conversations:
        chunk_text = f"מאמנת: {conv['trainer_message']} / מנהלת: {conv['manager_reply']}"
        metadata = {
            "trainer": str(conv["trainer"]),
            "category": str(conv["category"]),
        }
        chunks.append(
            Chunk(
                id=str(conv["id"]),
                text=chunk_text,
                metadata=metadata,
            )
        )
    return chunks


def populate_collection(chunks: list[Chunk]) -> int:
    """שומר את רשימת המקטעים באוסף הווקטורי ומחזיר את מספר המקטעים באוסף."""
    collection = get_collection()
    if chunks:
        collection.upsert(
            ids=[chunk.id for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            metadatas=[chunk.metadata for chunk in chunks],
        )
    return collection.count()


def offline_stage(path: str | Path = DEFAULT_CONVERSATIONS_PATH) -> int:
    """מבצע את השלב המקדים (Offline): טעינת השיחות למקטעים ואכלוס האוסף ב-ChromaDB."""
    chunks = load_chunks(path)
    return populate_collection(chunks)


def add_conversation(
    trainer: str,
    trainer_message: str,
    manager_reply: str,
    category: str = "כללי",
    path: str | Path = DEFAULT_CONVERSATIONS_PATH,
) -> Chunk:
    """מוסיף שיחה חדשה לקובץ ה-JSON ומטמיע אותה כמקטע חדש באוסף ה-ChromaDB."""
    file_path = Path(path)
    if file_path.exists():
        with file_path.open("r", encoding="utf-8") as f:
            conversations: list[dict[str, Any]] = json.load(f)
    else:
        conversations = []

    existing_ids = {str(conv.get("id")) for conv in conversations}
    numeric_ids = [
        int(conv["id"])
        for conv in conversations
        if str(conv.get("id", "")).isdigit()
    ]
    new_id = (max(numeric_ids) + 1) if numeric_ids else 1
    while str(new_id) in existing_ids:
        new_id += 1

    new_record: dict[str, Any] = {
        "id": new_id,
        "trainer": trainer,
        "category": category,
        "trainer_message": trainer_message,
        "manager_reply": manager_reply,
    }
    conversations.append(new_record)

    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8") as f:
        json.dump(conversations, f, ensure_ascii=False, indent=2)
        f.write("\n")

    chunk = Chunk(
        id=str(new_id),
        text=f"מאמנת: {trainer_message} / מנהלת: {manager_reply}",
        metadata={
            "trainer": str(trainer),
            "category": str(category),
        },
    )
    collection = get_collection()
    collection.upsert(
        ids=[chunk.id],
        documents=[chunk.text],
        metadatas=[chunk.metadata],
    )
    return chunk
