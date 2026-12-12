"""봇 실행: python -m studybot"""

import logging
import os
import sys

from dotenv import load_dotenv

from .bot import StudyBot
from .db import Storage
from .tracker import Tracker


def main() -> None:
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("DISCORD_TOKEN이 없어요. .env 파일에 봇 토큰을 넣어 주세요 (.env.example 참고).")
    db_path = os.getenv("DB_PATH", "data/study.db")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bot = StudyBot(Tracker(Storage(db_path)))
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()
