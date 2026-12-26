"""סקריפט הרצה לשלב ה-Offline הבונה את מאגר ה-RAG של השיחות."""

try:
    from source.rag_store import DEFAULT_CONVERSATIONS_PATH, offline_stage
except ModuleNotFoundError:
    from rag_store import DEFAULT_CONVERSATIONS_PATH, offline_stage  # type: ignore[no-redef]


def main() -> None:
    """מריץ את שלב ה-Offline ומדפיס כמה מקטעים נשמרו באוסף."""
    count = offline_stage(DEFAULT_CONVERSATIONS_PATH)
    print(f"נשמרו {count} מקטעים באוסף ה-RAG.")


if __name__ == "__main__":
    main()
