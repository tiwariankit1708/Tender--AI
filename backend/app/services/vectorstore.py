import os
from langchain_chroma import Chroma
from app.services.embeddings import get_embedding_model

# Define where the database will live on your local machine
CHROMA_PATH = os.path.join(os.path.dirname(__file__), "../data/chroma_db")

def get_vector_store(collection_name: str = "tenders"):
    """
    Returns a Chroma vector store instance. 
    If it doesn't exist, it will be created at CHROMA_PATH.
    """
    embedding_model = get_embedding_model()
    
    vector_store = Chroma(
        collection_name=collection_name,
        embedding_function=embedding_model,
        persist_directory=CHROMA_PATH
    )
    return vector_store


_COLLECTION_MAP = {
    "tender": "tenders",
    "tenders": "tenders",
    "bid": "bidders",
    "bidder": "bidders",
    "bidders": "bidders",
}


def document_exists(document_id: str, doc_type: str) -> bool:
    """Return True if at least one chunk is stored for document_id in doc_type."""
    collection_name = _COLLECTION_MAP.get(doc_type.lower())
    if collection_name is None:
        raise ValueError(f"Unsupported doc_type: {doc_type}")

    store = get_vector_store(collection_name=collection_name)
    found = store._collection.get(where={"document_id": document_id}, limit=1)
    return len(found.get("ids") or []) > 0