"""봇 실행: python -m studybot"""

import logging
import os
import re
import sys

from dotenv import load_dotenv

from .bot import StudyBot
from .db import Storage
from .tracker import Tracker


def main() -> None:
    load_dotenv()
    # 붙여 넣을 때 섞여 들어온 보이지 않는 문자·따옴표·공백을 지운다.
    token = re.sub(r"\x1b\[20[01]~", "", os.getenv("DISCORD_TOKEN", ""))
    token = re.sub(r"[^A-Za-z0-9._-]", "", token)
    if not token:
        sys.exit("DISCORD_TOKEN이 없어요. .env 파일에 봇 토큰을 넣어 주세요 (.env.example 참고).")
    if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", token, re.ASCII):
        sys.exit("DISCORD_TOKEN이 토큰 모양(글자.글자.글자)이 아니에요. 개발자 포털에서 다시 복사해 주세요.")
    db_path = os.getenv("DB_PATH", "data/study.db")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bot = StudyBot(Tracker(Storage(db_path)))
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()
