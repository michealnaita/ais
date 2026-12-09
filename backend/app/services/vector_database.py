from functools import lru_cache

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
from tokenizers import Tokenizer

from app.config import Config

# all-MiniLM-L6-v2 run through ONNX Runtime: Chroma's default model, named
# here so the API and the worker always embed with the same one. Changing it
# means deleting the collection and embedding every chunk again.
embedding_function = ONNXMiniLM_L6_V2()

# Tokens the model reads per text; it silently drops the rest. Two of them go
# to the [CLS] and [SEP] markers the tokenizer adds around every text.
MAX_EMBEDDING_TOKENS = embedding_function.max_tokens() - 2


@lru_cache
def get_chroma_client() -> ClientAPI:
    """One persistent ChromaDB client per process, created on first use so
    importing this module does not touch the disk."""
    Config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(
        path=str(Config.CHROMA_DIR),
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def get_collection() -> Collection:
    """The collection holding document chunk embeddings. Cosine distance,
    since similarity is compared between text embeddings."""
    return get_chroma_client().get_or_create_collection(
        name=Config.CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
        embedding_function=embedding_function,
    )


@lru_cache
def get_tokenizer() -> Tokenizer:
    """The embedding model's tokenizer, for counting tokens. Downloads the
    model on first use if it is not cached yet.

    The model's tokenizer.json pads and truncates every text to a fixed
    length (128), which would make every count the same, so both are turned
    off here."""
    # Private, but it is the only way to fetch the model without embedding
    embedding_function._download_model_if_not_exists()
    tokenizer_path = (
        embedding_function.DOWNLOAD_PATH
        / embedding_function.EXTRACTED_FOLDER_NAME
        / "tokenizer.json"
    )
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    return tokenizer
