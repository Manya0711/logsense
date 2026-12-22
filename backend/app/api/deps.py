"""Shared FastAPI dependencies. Everything is read from app.state so tests can swap it."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request
from logsense_ml.scoring import Scorer
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.llm.providers import LLMProvider


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


def get_session_factory(request: Request) -> sessionmaker[Session]:
    return request.app.state.session_factory  # type: ignore[no-any-return]


def get_scorer(request: Request) -> Scorer:
    return request.app.state.scorer  # type: ignore[no-any-return]


def get_llm_provider(request: Request) -> LLMProvider | None:
    return getattr(request.app.state, "llm_provider", None)


def get_db(factory: Annotated[sessionmaker[Session], Depends(get_session_factory)]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
    finally:
        session.close()


@dataclass(slots=True)
class Pagination:
    page: int
    page_size: int


def pagination(
    page: Annotated[int, Query(ge=1, description="1-based page number")] = 1,
    page_size: Annotated[int, Query(ge=1, le=200, description="Items per page (max 200)")] = 25,
) -> Pagination:
    return Pagination(page=page, page_size=page_size)


DbSession = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
PageParams = Annotated[Pagination, Depends(pagination)]
LLMProviderDep = Annotated[LLMProvider | None, Depends(get_llm_provider)]
