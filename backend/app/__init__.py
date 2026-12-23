"""TruthGuard Chronos Backend Application Package."""

import hashlib
import sys
import types


def _ensure_xxhash_fallback() -> None:
    """Register a pure-Python hashlib fallback if native xxhash DLL is blocked or missing."""
    if "xxhash" in sys.modules:
        return
    try:
        import xxhash  # noqa: F401
        return
    except (ImportError, OSError):
        sys.modules.pop("xxhash", None)

    class _PureHash:
        def __init__(self, data: bytes = b"", digest_size: int = 16, seed: int = 0) -> None:
            self._digest_size = digest_size
            self._hasher = hashlib.blake2b(
                digest_size=digest_size,
                person=seed.to_bytes(8, "little", signed=False),
            )
            if data:
                self._hasher.update(data)

        def update(self, data: bytes) -> None:
            self._hasher.update(data)

        def digest(self) -> bytes:
            return self._hasher.digest()

        def hexdigest(self) -> str:
            return self._hasher.hexdigest()

        def intdigest(self) -> int:
            return int.from_bytes(self._hasher.digest(), "big")

    fallback = types.ModuleType("xxhash")
    fallback.xxh3_128 = lambda data=b"", seed=0: _PureHash(data, 16, seed)
    fallback.xxh3_128_digest = lambda data=b"", seed=0: _PureHash(data, 16, seed).digest()
    fallback.xxh3_128_hexdigest = lambda data=b"", seed=0: _PureHash(data, 16, seed).hexdigest()
    fallback.xxh3_128_intdigest = lambda data=b"", seed=0: _PureHash(data, 16, seed).intdigest()
    fallback.xxh3_64 = lambda data=b"", seed=0: _PureHash(data, 8, seed)
    fallback.xxh3_64_digest = lambda data=b"", seed=0: _PureHash(data, 8, seed).digest()
    fallback.xxh3_64_hexdigest = lambda data=b"", seed=0: _PureHash(data, 8, seed).hexdigest()
    fallback.xxh3_64_intdigest = lambda data=b"", seed=0: _PureHash(data, 8, seed).intdigest()
    fallback.xxh64 = fallback.xxh3_64
    fallback.xxh32 = lambda data=b"", seed=0: _PureHash(data, 4, seed)
    sys.modules["xxhash"] = fallback


_ensure_xxhash_fallback()


