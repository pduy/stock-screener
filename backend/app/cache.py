"""Persistent TTL cache with disk fallback.

- In-memory cache for fast reads
- Disk persistence (JSON) so data survives restarts
- On cache miss, checks disk before going to the network
- Failed lookups (None values) cached with short TTL to avoid hammering
- Successful lookups cached with long TTL and persisted to disk
"""

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Default cache directory
CACHE_DIR = Path(__file__).resolve().parent.parent.parent / ".cache"


class PersistentTTLCache:
    """TTL cache that persists to disk as JSON files.

    Structure:
    - In-memory dict for hot lookups
    - JSON files in CACHE_DIR for persistence across restarts
    - On set(): write to both memory and disk
    - On get(): check memory first, then disk, then return None
    - On startup: lazy-load from disk on cache miss
    """

    def __init__(self, cache_dir: str | Path | None = None):
        self._store: dict[str, tuple[Any, float]] = {}
        self._cache_dir = Path(cache_dir) if cache_dir else CACHE_DIR
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._disk_load_cache: dict[str, bool] = {}  # Track which keys we've tried to load from disk
        self._disk_writes_pending = 0
        self._disk_write_interval = 10  # Batch disk writes every N sets

    def get(self, key: str) -> Optional[Any]:
        # 1. Check in-memory cache
        if key in self._store:
            value, expires_at = self._store[key]
            if time.time() <= expires_at:
                return value
            else:
                # Expired — remove from memory and disk
                del self._store[key]
                self._delete_disk(key)
                return None

        # 2. Check disk cache (lazy load)
        if key not in self._disk_load_cache:
            self._disk_load_cache[key] = True
            disk_value = self._load_from_disk(key)
            if disk_value is not None:
                value, expires_at = disk_value
                if time.time() <= expires_at:
                    # Still valid — promote to memory
                    self._store[key] = (value, expires_at)
                    return value
                else:
                    # Expired on disk — clean up
                    self._delete_disk(key)

        return None

    def set(self, key: str, value: Any, ttl: float) -> None:
        expires_at = time.time() + ttl
        self._store[key] = (value, expires_at)
        self._disk_load_cache[key] = True  # Don't re-load from disk

        # Persist to disk — only for JSON-serializable values with reasonable TTL
        # Skip DataFrames, None values, and very short TTLs
        if value is not None and ttl >= 60:
            try:
                json.dumps(value, default=self._json_default)
                self._save_to_disk(key, value, expires_at)
            except (TypeError, ValueError):
                # Not JSON-serializable (e.g., DataFrames) — skip disk persistence
                pass

        self._disk_writes_pending += 1

    def delete(self, key: str) -> None:
        self._store.pop(key, None)
        self._delete_disk(key)

    def clear(self) -> None:
        self._store.clear()
        self._disk_load_cache.clear()
        # Don't delete disk cache on clear() — it's a valuable persistence layer
        # Only clear memory (e.g., for testing)

    def _disk_path(self, key: str) -> Path:
        # Sanitize key for filesystem
        safe_key = key.replace("/", "_").replace("\\", "_").replace(":", "_").replace(" ", "_")
        return self._cache_dir / f"{safe_key}.json"

    def _save_to_disk(self, key: str, value: Any, expires_at: float) -> None:
        path = self._disk_path(key)
        try:
            data = {
                "value": value,
                "expires_at": expires_at,
            }
            # Use atomic write (write to temp, then rename)
            tmp_path = path.with_suffix(".tmp")
            with open(tmp_path, "w") as f:
                json.dump(data, f, default=self._json_default)
            os.replace(tmp_path, path)
        except Exception as e:
            logger.debug(f"Failed to persist cache key {key} to disk: {e}")

    def _load_from_disk(self, key: str) -> Optional[tuple[Any, float]]:
        path = self._disk_path(key)
        if not path.exists():
            return None
        try:
            with open(path, "r") as f:
                data = json.load(f, object_hook=self._object_hook)
            return (data["value"], data["expires_at"])
        except Exception as e:
            logger.debug(f"Failed to load cache key {key} from disk: {e}")
            return None

    def _delete_disk(self, key: str) -> None:
        path = self._disk_path(key)
        try:
            if path.exists():
                path.unlink()
        except Exception as e:
            logger.debug(f"Failed to delete cache key {key} from disk: {e}")

    @staticmethod
    def _json_default(obj):
        """Handle non-JSON-serializable types."""
        import pandas as pd
        import numpy as np

        if isinstance(obj, pd.DataFrame):
            return {"__type__": "DataFrame", "__data__": obj.to_dict(orient="split"), "__columns__": list(obj.columns), "__dtypes__": {c: str(dt) for c, dt in obj.dtypes.items()}}
        if isinstance(obj, pd.Series):
            return {"__type__": "Series", "__data__": obj.tolist(), "__name__": obj.name}
        if isinstance(obj, np.ndarray):
            return {"__type__": "ndarray", "__data__": obj.tolist()}
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, pd.Timestamp):
            return {"__type__": "Timestamp", "__data__": obj.isoformat()}
        raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

    @staticmethod
    def _object_hook(obj):
        """Custom object hook for JSON deserialization."""
        import pandas as pd
        import numpy as np

        if isinstance(obj, dict):
            if obj.get("__type__") == "DataFrame":
                data = obj.get("__data__", {})
                try:
                    df = pd.DataFrame(
                        index=data.get("index", []),
                        columns=obj.get("__columns__", data.get("columns", [])),
                        data=data.get("data", []),
                    )
                    # Restore datetime index if it was saved as strings
                    if len(df.index) > 0 and isinstance(df.index[0], str):
                        try:
                            df.index = pd.to_datetime(df.index, utc=True)
                        except (ValueError, TypeError):
                            pass
                    return df
                except Exception:
                    return obj
            elif obj.get("__type__") == "Series":
                return pd.Series(obj["__data__"], name=obj.get("__name__"))
            elif obj.get("__type__") == "ndarray":
                return np.array(obj["__data__"])
            elif obj.get("__type__") == "Timestamp":
                return pd.Timestamp(obj["__data__"])
        return obj

    def cleanup_expired(self) -> int:
        """Remove all expired entries from both memory and disk. Returns count removed."""
        now = time.time()
        removed = 0
        # Clean memory
        expired_keys = [k for k, (_, exp) in self._store.items() if exp <= now]
        for key in expired_keys:
            del self._store[key]
            self._delete_disk(key)
            removed += 1
        return removed

    def disk_stats(self) -> dict:
        """Return stats about the disk cache."""
        files = list(self._cache_dir.glob("*.json"))
        total_size = sum(f.stat().st_size for f in files if f.exists())
        return {
            "disk_files": len(files),
            "disk_size_mb": round(total_size / 1024 / 1024, 2),
            "memory_keys": len(self._store),
        }


# Global cache instance — persistent across restarts
cache = PersistentTTLCache()