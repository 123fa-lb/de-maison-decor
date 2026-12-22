"""One shared MongoDB connection. Login, images (30 days), runs and the cost report all live there,
because the server's own disk is wiped on every restart."""
import os
import threading

_client, _lock = None, threading.Lock()


def database():
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                uri = os.getenv("MONGODB_URI", "").strip()
                if not uri:
                    raise RuntimeError("MONGODB_URI is missing from .env")
                if uri.startswith("mongomock"):  # tests and demo only
                    import mongomock
                    _client = mongomock.MongoClient()
                else:
                    from pymongo import MongoClient
                    _client = MongoClient(uri, serverSelectionTimeoutMS=8000, connectTimeoutMS=8000,
                                          socketTimeoutMS=30000, maxPoolSize=20, retryWrites=True, retryReads=True)
    return _client[os.getenv("MONGODB_DB_NAME", "de_maison_decor")]
