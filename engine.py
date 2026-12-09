"""Логика диалога Ростика. Не зависит от ВКонтакте: принимает (uid, text, payload), возвращает список Reply."""
from __future__ import annotations

import json
import random
import string
from dataclasses import dataclass, field
from datetime import datetime, timezone

from content import Content
from storage import Storage

DEFAULT_TEXTS = {
    "MENU": "🌿 Главное меню. Выбери, чем займёмся вместе с Ростиком:",
    "UNKNOWN": "🌿 Ростик пока понимает только кнопки. Выбери вариант ниже 👇",
    "STALE": "🌿 Эта кнопка из прошлого шага. Продолжим с того места, где мы остановились 👇",
    "FORGOT": "🌿 Готово! Ростик забыл всё, что помнил о тебе. Можно начать заново.",
}
START_WORDS = {"начать", "start", "/start", "привет", "старт", "ростик"}
MENU_WORDS = {"меню", "menu", "/menu", "главное меню", "в меню"}
FORGET_WORDS = {"удалить мои данные", "/forget"}
CAT_EMOJI = {"Вода": "💧", "Электроэнергия": "💡", "Продукты питания": "🍎",
             "Вещи и покупки": "👕", "Быт и привычки": "🏠"}


@dataclass
class Button:
    label: str
    payload: dict
    color: str = "secondary"  # primary | secondary | positive | negative


@dataclass
class Reply:
    text: str
    rows: list[list[Button]] = field(default_factory=list)
    image: str | None = None  # ID экрана; картинка берётся из assets/images.json


def go(label, target, color="secondary"):
    return Button(label, {"a": "go", "t": target}, color)


MENU_BTN = go("🏠 Меню", "MENU")


class Engine:
    def __init__(self, content: Content, storage: Storage, rng: random.Random | None = None,
                 shuffle_modules=("SHOP", "MARK")):
        self.c = content
        self.s = storage
        self.rng = rng or random.Random()
        self.shuffle_modules = set(shuffle_modules)

    # ------------------------------------------------------------------ вход
    def handle(self, uid: int, text: str = "", payload: dict | None = None) -> list[Reply]:
        st = self.s.load(uid)
        text = (text or "").strip()
        if payload:
            if payload.get("command") == "start":
                return self._start(uid)
            fn = getattr(self, f"a_{payload.get('a')}", None)
            return fn(uid, st, payload) if fn else self._stale(uid, st)
        low = text.lower()
        if low in FORGET_WORDS:
            self.s.delete(uid)
            return [Reply(DEFAULT_TEXTS["FORGOT"], [[Button("Начать", {"command": "start"}, "primary")]])]
        if low in START_WORDS:
            return self._start(uid)
        if low in MENU_WORDS:
            return self._menu(uid)
        return [Reply(self._t("UNKNOWN"))] + self._resume(uid, st)

    def _t(self, key):
        svc = self.c.service.get(key)
        return svc.text if svc and svc.text else DEFAULT_TEXTS[key]

    # --------------------------------------------------------- общие экраны
    def _start(self, uid):
        self.s.save(uid, {"screen": "start"})
        svc = self.c.service["START"]
        label = svc.buttons[0] if svc.buttons else "Открыть меню"
        return [Reply(svc.text, [[go(label, "MENU", "positive")]], image="START")]

    def _menu(self, uid):
        self.s.save(uid, {"screen": "menu"})
        text = self._t("MENU")
        tid, _ = self.s.get_active_task(uid)
        task = self.c.task(tid) if tid else None
        if task:
            text += f"\n\n🎯 У тебя есть активное задание: «{task.title}»"
        rows = [[go(label, target, "primary" if target != "ABOUT" else "secondary")]
                for label, target in self.c.menu_buttons]
        return [Reply(text, rows)]

    def _resume(self, uid, st):
        """Показать текущий экран заново (для произвольных сообщений и устаревших кнопок)."""
        screen = st.get("screen")
        if screen == "quiz_q":
            return [self._question(st)]
        if screen == "quiz_fb":
            return [Reply("Нажми кнопку, чтобы продолжить 👇", [[self._next_btn(st)], [MENU_BTN]])]
        return self._menu(uid)

    def _stale(self, uid, st):
        return [Reply(self._t("STALE"))] + self._resume(uid, st)

    def a_go(self, uid, st, p):
        t = p.get("t", "")
        if t == "START":
            return self._start(uid)
        if t == "ABOUT":
            svc = self.c.service["ABOUT"]
            return [Reply(svc.text, [[go(svc.buttons[0] if svc.buttons else "🏠 Меню", "MENU", "positive")]])]
        if t == "HOME_MENU":
            return self._home_menu(uid)
        if t == "TASK_MENU":
            return self._task_menu(uid)
        if t.endswith("_INTRO") and t[:-6] in ("HAB", "SHOP", "MARK", "HOME", "TASK"):
            return self._intro(uid, t[:-6])
        return self._menu(uid)

    def _intro(self, uid, key):
        self.s.save(uid, {"screen": "intro"})
        svc = self.c.service[f"{key}_INTRO"]
        label = svc.buttons[0] if svc.buttons else "Начать"
        if key in self.c.modules:
            first = Button(label, {"a": "begin", "m": key}, "positive")
        else:
            first = go(label, "HOME_MENU" if key == "HOME" else "TASK_MENU", "positive")
        return [Reply(svc.text, [[first], [MENU_BTN]], image=f"{key}_INTRO")]

    # ------------------------------------------------------------- тесты
    def a_begin(self, uid, st, p):
        mod = p.get("m")
        if mod not in self.c.modules:
            return self._stale(uid, st)
        st = {"screen": "quiz_q", "mod": mod, "i": 0, "score": 0}  # повторный запуск обнуляет баллы
        st["order"] = self._new_order(mod, 0)
        self.s.save(uid, st)
        return [self._question(st)]

    def _new_order(self, mod, i):
        letters = [o.letter for o in self.c.modules[mod].questions[i].options]
        if mod in self.shuffle_modules:
            self.rng.shuffle(letters)
        return letters

    def _question(self, st) -> Reply:
        qs = self.c.modules[st["mod"]].questions
        q = qs[st["i"]]
        head = f"Вопрос {st['i'] + 1} из {len(qs)}" + (f" · {q.title}" if q.title else "")
        lines, btns = [head, "", q.text, ""], []
        for pos, letter in enumerate(st["order"]):
            shown = string.ascii_uppercase[pos]
            lines.append(f"{shown}. {q.option(letter).label}")
            btns.append(Button(shown, {"a": "ans", "q": q.id, "o": letter}, "primary"))
        return Reply("\n".join(lines), [btns, [MENU_BTN]])

    def _current_q(self, st):
        if st.get("screen") != "quiz_q":
            return None
        return self.c.modules[st["mod"]].questions[st["i"]]

    def a_ans(self, uid, st, p):
        q = self._current_q(st)
        opt = q.option(p.get("o")) if q and p.get("q") == q.id else None
        if not opt:
            return self._stale(uid, st)  # устаревшая или повторная кнопка — баллы не начисляем
        st["score"] += opt.points
        if not self.c.modules[st["mod"]].has_feedback:
            return self._advance(uid, st)
        st["screen"] = "quiz_fb"
        self.s.save(uid, st)
        if st["mod"] == "SHOP":
            mark = "✅" if opt.recommended else "🤔"
            text = f"{mark} {opt.reaction}\n\n{opt.explanation}\n\n💡 Экосовет: {opt.tip}"
        else:
            text = f"{'✅' if opt.points else '🤔'} {opt.explanation}"
        return [Reply(text, [[self._next_btn(st)], [MENU_BTN]])]

    def _next_btn(self, st):
        qs = self.c.modules[st["mod"]].questions
        last = st["i"] + 1 >= len(qs)
        return Button("Показать итог 🏁" if last else "Дальше ➡", {"a": "nxt", "q": qs[st["i"]].id}, "positive")

    def a_nxt(self, uid, st, p):
        if st.get("screen") != "quiz_fb" or self.c.modules[st["mod"]].questions[st["i"]].id != p.get("q"):
            return self._stale(uid, st)
        return self._advance(uid, st)

    def _advance(self, uid, st):
        st["i"] += 1
        mod = st["mod"]
        if st["i"] >= len(self.c.modules[mod].questions):
            return self._result(uid, st)
        st["screen"] = "quiz_q"
        st["order"] = self._new_order(mod, st["i"])
        self.s.save(uid, st)
        return [self._question(st)]

    def _result(self, uid, st):
        mod, score = st["mod"], st["score"]
        svc = self.c.service[self.c.result_id(mod, score)]
        text = svc.text
        if mod in ("HAB", "MARK"):
            text += f"\n\n📊 Твой результат: {score} из {self.c.modules[mod].max_score}"
        rows = []
        for label in svc.buttons:
            low = label.lower()
            if "повтор" in low:
                rows.append([Button("🔁 " + label, {"a": "begin", "m": mod})])
            elif "меню" in low:
                rows.append([go("🏠 " + label, "MENU")])
            else:
                rows.append([go(label, svc.next, "positive")])
        self.s.save(uid, {"screen": "result", "mod": mod})
        return [Reply(text, rows)]

    # -------------------------------------------------- экология дома
    def _home_menu(self, uid):
        self.s.save(uid, {"screen": "home"})
        rows = [[Button(f"{CAT_EMOJI.get(cat, '🌱')} {cat}", {"a": "hcat", "c": i}, "primary")]
                for i, cat in enumerate(self.c.home_categories)]
        return [Reply("🏠 Выбери тему, и Ростик расскажет, что можно попробовать:", rows + [[MENU_BTN]])]

    def a_hcat(self, uid, st, p):
        cats = self.c.home_categories
        try:
            cat = cats[int(p.get("c"))]
        except (TypeError, ValueError, IndexError):
            return self._home_menu(uid)
        return [self._card(uid, [c for c in self.c.cards if c.category == cat][0])]

    def _card(self, uid, card):
        self.s.save(uid, {"screen": "home"})
        same = [c for c in self.c.cards if c.category == card.category]
        pos = same.index(card) + 1
        text = (f"{CAT_EMOJI.get(card.category, '🌱')} {card.category} · совет {pos} из {len(same)}\n\n"
                f"{card.title}\n\n{card.text}\n\n🌍 Польза: {card.benefit}\n"
                f"💰 Экономия: {card.saving}\n🌿 Совет Ростика: {card.tip}")
        rows, line = [], []
        for label in card.buttons:
            low = label.lower()
            if "попробую" in low:
                line.append(Button(label, {"a": "hre", "r": "TRY", "id": card.id}, "positive"))
            elif "уже" in low:
                line.append(Button(label, {"a": "hre", "r": "DONE", "id": card.id}, "positive"))
            elif "следующ" in low:
                rows.append(line); line = []
                rows.append([Button(label, {"a": "hnext", "id": card.id})])
            elif "тем" in low:
                rows.append([go(label, "HOME_MENU")])
        if line:
            rows.insert(0, line)
        rows.append([MENU_BTN])
        return Reply(text, [r for r in rows if r])

    def a_hre(self, uid, st, p):
        card = self.c.card(p.get("id"))
        key = {"TRY": "HOME_TRY", "DONE": "HOME_DONE"}.get(p.get("r"))
        if not card or not key:
            return self._home_menu(uid)
        svc = self.c.service[key]
        rows = []
        for label in svc.buttons:
            if "следующ" in label.lower():
                rows.append([Button(label, {"a": "hnext", "id": card.id}, "positive")])
            else:
                rows.append([go(label, "HOME_MENU")])
        rows.append([MENU_BTN])
        return [Reply(svc.text, rows)]

    def a_hnext(self, uid, st, p):
        card = self.c.card(p.get("id"))
        if not card:
            return self._home_menu(uid)
        same = [c for c in self.c.cards if c.category == card.category]
        return [self._card(uid, same[(same.index(card) + 1) % len(same)])]

    # ------------------------------------------------ экопривычка недели
    def _task_menu(self, uid):
        self.s.save(uid, {"screen": "task"})
        rows = [[Button("🎲 Случайное задание", {"a": "trnd"}, "primary")],
                [Button("🗂 Выбрать по теме", {"a": "tthemes"}, "primary")]]
        tid, _ = self.s.get_active_task(uid)
        text = "🎯 Как выберем задание на неделю?"
        task = self.c.task(tid) if tid else None
        if task:
            text += f"\n\nСейчас у тебя в работе: «{task.title}»"
            rows.insert(0, [Button("▶ Моё активное задание", {"a": "tactive"}, "positive")])
        return [Reply(text, rows + [[MENU_BTN]])]

    def a_tthemes(self, uid, st, p):
        rows = [[Button(cat, {"a": "tcat", "c": i})] for i, cat in enumerate(self.c.task_categories)]
        return [Reply("🗂 Выбери тему:", rows + [[go("⬅ Назад", "TASK_MENU")], [MENU_BTN]])]

    def a_tcat(self, uid, st, p):
        try:
            cat = self.c.task_categories[int(p.get("c"))]
        except (TypeError, ValueError, IndexError):
            return self._task_menu(uid)
        rows = [[Button(t.title, {"a": "tshow", "id": t.id})] for t in self.c.tasks if t.category == cat]
        return [Reply(f"🗂 {cat}. Какое задание выберешь?", rows + [[go("⬅ Назад", "TASK_MENU")], [MENU_BTN]])]

    def a_trnd(self, uid, st, p):
        return [self._task_card(self.rng.choice(self.c.tasks))]

    def a_tshow(self, uid, st, p):
        task = self.c.task(p.get("id"))
        return [self._task_card(task)] if task else self._task_menu(uid)

    def _task_card(self, t):
        text = (f"🎯 {t.title}\nТема: {t.category} · срок: до {t.days} дн.\n\n{t.instruction}\n\n"
                f"💭 Подумай потом: {t.reflection}")
        rows = []
        for label in t.buttons:
            low = label.lower()
            if "берусь" in low:
                rows.append([Button(label, {"a": "ttake", "id": t.id}, "positive")])
            elif "друго" in low:
                rows.append([go(label, "TASK_MENU")])
            else:
                rows.append([go("🏠 " + label, "MENU")])
        return Reply(text, rows)

    def a_ttake(self, uid, st, p):
        task = self.c.task(p.get("id"))
        if not task:
            return self._task_menu(uid)
        self.s.set_active_task(uid, task.id)
        return [self._active_reply(task)]

    def _active_reply(self, task):
        svc = self.c.service["TASK_ACTIVE"]
        text = f"{svc.text}\n\n🎯 {task.title}\n{task.instruction}\n⏱ Срок: до {task.days} дн."
        rows = []
        for label in svc.buttons:
            low = label.lower()
            if "выполнил" in low:
                rows.append([Button(label, {"a": "tdone", "id": task.id}, "positive")])
            elif "друго" in low:
                rows.append([go(label, "TASK_MENU")])
            else:
                rows.append([go("🏠 " + label, "MENU")])
        return Reply(text, rows)

    def a_tactive(self, uid, st, p):
        tid, _ = self.s.get_active_task(uid)
        task = self.c.task(tid) if tid else None
        return [self._active_reply(task)] if task else self._task_menu(uid)

    def a_tdone(self, uid, st, p):
        tid, _ = self.s.get_active_task(uid)
        if not tid or tid != p.get("id"):
            return [Reply("🌿 Это задание уже закрыто или не выбрано. Давай выберем новое!")] + self._task_menu(uid)
        svc = self.c.service["TASK_FEEDBACK"]
        levels = ["EASY", "MID", "HARD"]
        rows = [[Button(label, {"a": "tfb", "id": tid, "l": levels[i]}, "primary")]
                for i, label in enumerate(svc.buttons[:3])]
        return [Reply(svc.text, rows)]

    def a_tfb(self, uid, st, p):
        tid, _ = self.s.get_active_task(uid)
        level = p.get("l")
        if not tid or tid != p.get("id") or level not in ("EASY", "MID", "HARD"):
            return [Reply("🌿 Это задание уже закрыто или не выбрано. Давай выберем новое!")] + self._task_menu(uid)
        task = self.c.task(tid)
        svc = self.c.service[f"TASK_DONE_{level}"]
        self.s.set_active_task(uid, None)  # задание завершено, самооценка не сохраняется
        text = svc.text + (f"\n\n💭 {task.reflection}" if task else "")
        rows = []
        for label in svc.buttons:
            rows.append([go(label, "TASK_MENU", "positive")] if "задани" in label.lower()
                        else [go("🏠 " + label, "MENU")])
        return [Reply(text, rows)]
