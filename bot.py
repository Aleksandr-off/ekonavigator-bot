"""Точка входа: python bot.py"""
from __future__ import annotations

import json
import logging
import os
import time

from content import Content
from engine import Engine, Reply
from storage import Storage
from vk import VK


def load_env(path=".env"):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    load_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("bot")
    token, group = os.environ.get("VK_GROUP_TOKEN"), int(os.environ.get("VK_GROUP_ID", "0"))
    if not token or not group:
        raise SystemExit("Заполните VK_GROUP_TOKEN и VK_GROUP_ID в файле .env")

    content = Content(os.environ.get("CONTENT_PATH", "content/EkoNavigator_Rostik_content.xlsx"))  # падает с понятной ошибкой
    storage = Storage(os.environ.get("DB_PATH", "data/bot.sqlite3"))
    engine = Engine(content, storage)
    vk = VK(token, group, os.environ.get("ASSETS_DIR", "assets"))
    retention = int(os.environ.get("RETENTION_DAYS", "180"))
    last_purge = 0.0
    log.info("Ростик запущен. Контент загружен: %s", {k: len(m.questions) for k, m in content.modules.items()})

    for msg in vk.events():
        if time.time() - last_purge > 86400:
            log.info("Удалено устаревших записей: %s", storage.purge_older_than(retention))
            last_purge = time.time()
        uid = msg.get("from_id", 0)
        if uid <= 0:  # сообщения от сообществ игнорируем
            continue
        try:
            payload = json.loads(msg["payload"]) if msg.get("payload") else None
            if not isinstance(payload, dict):
                payload = None
        except ValueError:
            payload = None
        try:
            replies = engine.handle(uid, msg.get("text", ""), payload)
        except Exception:
            log.exception("Ошибка обработки сообщения")
            replies = engine.handle(uid, "меню")
        for r in replies:
            try:
                vk.send(msg.get("peer_id", uid), r)
            except Exception:
                log.exception("Не удалось отправить сообщение")


if __name__ == "__main__":
    main()
