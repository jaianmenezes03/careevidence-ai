"""Domain errors in place of driver errors, whose details quote stored rows."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import DataError, DBAPIError, IntegrityError

from careevidence.domain.errors import UpstreamUnavailableError, ValidationError


class StoredConflictError(ValidationError):
    """A database constraint refused the change."""

    def __init__(self) -> None:
        super().__init__("The change conflicts with stored records.")


@contextmanager
def database_errors() -> Iterator[None]:
    """Replace driver errors, because PostgreSQL quotes stored rows in their details."""
    try:
        yield
    except IntegrityError:
        raise StoredConflictError from None
    except DataError:
        raise ValidationError("A value does not fit the database.") from None
    except DBAPIError:
        raise UpstreamUnavailableError from None
