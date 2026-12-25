from __future__ import annotations

from typing import Any, List, Tuple

from fastapi import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 500


def pagination_headers(response: Response, total: int, page: int, page_size: int) -> None:
    """Expose pagination metadata without changing the JSON list contract."""
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Page"] = str(page)
    response.headers["X-Page-Size"] = str(page_size)


def paginate(
    db: Session,
    query: Any,
    page: int,
    page_size: int,
    *order_by: Any,
) -> Tuple[List[Any], int]:
    """Run ``query`` for one page and return ``(rows, total)``.

    ``rows`` is the result of ``db.execute(...).all()`` so callers keep working
    with either ORM entities or column tuples.
    """
    count_query = select(func.count()).select_from(query.order_by(None).subquery())
    total = int(db.scalar(count_query) or 0)
    stmt = query.order_by(*order_by) if order_by else query
    rows = db.execute(
        stmt.offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), total


def paginate_scalars(
    db: Session,
    query: Any,
    page: int,
    page_size: int,
    *order_by: Any,
) -> Tuple[List[Any], int]:
    """Same as :func:`paginate` but returns the first column as a flat list."""
    rows, total = paginate(db, query, page, page_size, *order_by)
    return [row[0] for row in rows], total
