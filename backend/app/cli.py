"""Operational commands, run once per deployment before the API workers start.

    python -m app.cli recover-interrupted
"""

from __future__ import annotations

import argparse
import logging

from app.core.config import get_settings
from app.db.session import build_engine, build_session_factory
from app.services.ingestion import fail_interrupted_files

logger = logging.getLogger("app.cli")


def recover_interrupted() -> int:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    try:
        with build_session_factory(engine)() as session:
            count = fail_interrupted_files(session)
    finally:
        engine.dispose()
    logger.info("Marked %d interrupted file(s) as failed.", count)
    return count


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    parser.add_argument("command", choices=["recover-interrupted"])
    args = parser.parse_args()
    logging.basicConfig(level=get_settings().log_level.upper(),
                        format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    if args.command == "recover-interrupted":
        recover_interrupted()


if __name__ == "__main__":
    main()
