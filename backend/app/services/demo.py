"""Demo deployments: load a sample log file once, so a fresh database shows real results.

Enabled by DEMO_SEED_FILE. The file goes through the same pipeline as an upload; it is
registered at start-up and processed in a background thread, so the server answers
health checks at once even on a slow instance.
"""

from __future__ import annotations

import logging
import shutil
import threading
import uuid

from logsense_ml.scoring import Scorer
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import FileStatus, LogFile
from app.repositories import logs as repo
from app.services.ingestion import process_log_file

logger = logging.getLogger(__name__)

# Any fixed number: serialises the check-and-register step across API workers.
SEED_LOCK_KEY = 7_310_001


def register_demo_seed(session_factory: sessionmaker[Session], settings: Settings) -> int | None:
    """Register the seed file for processing unless the database already holds data.

    Returns the new file's id, or None when there is nothing to do. Files that failed
    do not count, so a seed interrupted by a restart is loaded again next time.
    """
    path = settings.demo_seed_file
    if path is None:
        return None
    if not path.is_file():
        logger.warning("Demo seed file %s not found; skipping.", path)
        return None

    with session_factory() as session:
        if session.get_bind().dialect.name == "postgresql":
            # Held until commit, so two workers starting together register it once.
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SEED_LOCK_KEY})
        existing = session.scalar(
            select(func.count()).select_from(LogFile).where(LogFile.status != FileStatus.FAILED)
        )
        if existing:
            return None

        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        suffix = path.suffix.lower()
        dest = settings.upload_dir / f"{uuid.uuid4().hex}{suffix}"
        shutil.copyfile(path, dest)
        user = repo.get_or_create_user(session, settings.default_user_email)
        log_file = LogFile(
            user_id=user.id,
            original_filename=path.name,
            stored_path=str(dest),
            file_format=suffix.lstrip("."),
            size_bytes=dest.stat().st_size,
            status=FileStatus.PENDING,
        )
        session.add(log_file)
        session.commit()
        logger.info("Registered demo seed %s as file %s", path.name, log_file.id)
        return log_file.id


def seed_demo_data(session_factory: sessionmaker[Session], scorer: Scorer, settings: Settings) -> None:
    """Register and process the seed file. Never raises: a failed seed must not stop the API."""
    try:
        file_id = register_demo_seed(session_factory, settings)
        if file_id is not None:
            process_log_file(file_id, session_factory, scorer)
    except Exception:  # noqa: BLE001
        logger.exception("Demo seeding failed")


def start_demo_seeding(session_factory: sessionmaker[Session], scorer: Scorer, settings: Settings) -> threading.Thread:
    thread = threading.Thread(
        target=seed_demo_data, args=(session_factory, scorer, settings), name="demo-seed", daemon=True
    )
    thread.start()
    return thread
