from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from fastapi import HTTPException

hasher = PasswordHasher()
_cupos_argon2 = BoundedSemaphore(4)


@contextmanager
def cupo_argon2() -> Iterator[None]:
    if not _cupos_argon2.acquire(timeout=2):
        raise HTTPException(
            status_code=503,
            detail="Servicio ocupado, intenta de nuevo",
            headers={"Retry-After": "5"},
        )

    try:
        yield
    finally:
        _cupos_argon2.release()