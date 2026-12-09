"""Минимальный клиент VK API (Bots Long Poll) на requests — без сторонних SDK."""
from __future__ import annotations

import json
import logging
import os
import random
import time

import requests

from engine import Reply

log = logging.getLogger("vk")
API = "https://api.vk.com/method/"
VERSION = "5.199"


class VKError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"VK error {code}: {msg}")
        self.code = code


def build_keyboard(rows) -> str:
    buttons = []
    for row in rows[:10]:
        buttons.append([{
            "action": {"type": "text", "label": b.label[:40], "payload": json.dumps(b.payload, ensure_ascii=False)},
            "color": b.color,
        } for b in row[:4]])
    return json.dumps({"one_time": False, "inline": False, "buttons": buttons}, ensure_ascii=False)


class VK:
    def __init__(self, token: str, group_id: int, assets_dir: str = "assets", cache_path: str = "data/attachments.json"):
        self.token, self.group_id = token, group_id
        self.assets_dir, self.cache_path = assets_dir, cache_path
        self.http = requests.Session()
        self.cache = self._load(cache_path)
        self.images = self._load(os.path.join(assets_dir, "images.json"))

    @staticmethod
    def _load(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def call(self, method, **params):
        params.update(access_token=self.token, v=VERSION)
        for attempt in range(3):
            data = self.http.post(API + method, data=params, timeout=35).json()
            err = data.get("error")
            if not err:
                return data["response"]
            if err["error_code"] in (6, 9) and attempt < 2:  # лимиты частоты — подождать и повторить
                time.sleep(1 + attempt)
                continue
            raise VKError(err["error_code"], err.get("error_msg"))

    # ---------- картинки Ростика ----------
    def _attachment(self, peer_id, key):
        fname = self.images.get(key)
        if not fname:
            return None
        if fname in self.cache:
            return self.cache[fname]
        path = os.path.join(self.assets_dir, fname)
        if not os.path.exists(path):
            log.warning("Нет файла картинки %s", path)
            return None
        srv = self.call("photos.getMessagesUploadServer", peer_id=peer_id)
        with open(path, "rb") as f:
            up = self.http.post(srv["upload_url"], files={"photo": f}, timeout=60).json()
        saved = self.call("photos.saveMessagesPhoto", photo=up["photo"], server=up["server"], hash=up["hash"])[0]
        att = f"photo{saved['owner_id']}_{saved['id']}"
        self.cache[fname] = att
        os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f)
        return att

    # ---------- отправка ----------
    def send(self, peer_id: int, reply: Reply):
        params = dict(peer_id=peer_id, random_id=random.getrandbits(31), message=reply.text, dont_parse_links=1)
        if reply.rows:
            params["keyboard"] = build_keyboard(reply.rows)
        if reply.image:
            try:
                att = self._attachment(peer_id, reply.image)
                if att:
                    params["attachment"] = att
            except Exception:
                log.exception("Не удалось прикрепить картинку — отправляем без неё")
        self.call("messages.send", **params)

    # ---------- Long Poll ----------
    def events(self):
        """Бесконечный генератор событий message_new."""
        server = None
        while True:
            try:
                if not server:
                    server = self.call("groups.getLongPollServer", group_id=self.group_id)
                r = self.http.get(server["server"], params={"act": "a_check", "key": server["key"],
                                                            "ts": server["ts"], "wait": 25}, timeout=40).json()
                if "failed" in r:
                    if r["failed"] == 1:
                        server["ts"] = r["ts"]
                    else:
                        server = None
                    continue
                server["ts"] = r["ts"]
                for upd in r.get("updates", []):
                    if upd.get("type") == "message_new":
                        yield upd["object"]["message"]
            except (requests.RequestException, VKError, ValueError) as e:
                log.warning("Long Poll: %s; повтор через 5 с", e)
                server = None
                time.sleep(5)
