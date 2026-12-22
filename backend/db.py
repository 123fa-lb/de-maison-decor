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
                # MONGO_URI is the name the earlier studio used on Render
                uri = (os.getenv("MONGODB_URI") or os.getenv("MONGO_URI") or "").strip()
                if not uri:
                    raise RuntimeError("MONGODB_URI is missing from .env")
                if uri.startswith("mongomock"):  # tests and demo only
                    import mongomock
                    _client = mongomock.MongoClient()
                else:
                    import certifi
                    from pymongo import MongoClient
                    _client = MongoClient(uri, serverSelectionTimeoutMS=8000, connectTimeoutMS=8000,
                                          socketTimeoutMS=30000, maxPoolSize=20, retryWrites=True, retryReads=True,
                                          tlsCAFile=certifi.where() if uri.startswith("mongodb+srv") else None)
    default = "de_maison_decor" if os.getenv("MONGODB_URI") else "ai_image_tool"
    return _client[os.getenv("MONGODB_DB_NAME") or default]
