"""Загрузка контента из Excel. Контент живёт ТОЛЬКО в xlsx — логика бота его не содержит."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import openpyxl


class ContentError(Exception):
    pass


@dataclass
class Option:
    letter: str
    label: str
    points: int = 0
    reaction: str = ""
    explanation: str = ""
    tip: str = ""
    recommended: bool = False


@dataclass
class Question:
    id: str
    n: int
    title: str
    text: str
    options: list[Option] = field(default_factory=list)

    def option(self, letter):
        return next((o for o in self.options if o.letter == letter), None)


@dataclass
class Module:
    key: str
    questions: list[Question]

    @property
    def max_score(self) -> int:
        return sum(max(o.points for o in q.options) for q in self.questions)

    @property
    def has_feedback(self) -> bool:
        return any(o.explanation or o.reaction for q in self.questions for o in q.options)


@dataclass
class Service:
    id: str
    text: str
    buttons: list[str]
    next: str


@dataclass
class Card:
    id: str
    n: int
    category: str
    title: str
    text: str
    benefit: str
    saving: str
    tip: str
    buttons: list[str]


@dataclass
class Task:
    id: str
    n: int
    category: str
    title: str
    days: str
    instruction: str
    reflection: str
    buttons: list[str]


def _split_buttons(s: str) -> list[str]:
    return [b.strip() for b in s.split("|") if b.strip()]


def _rows(ws):
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(it)]
    for r in it:
        if r is None or all(c is None or str(c).strip() == "" for c in r):
            continue
        yield {header[i]: ("" if c is None else str(c).strip()) for i, c in enumerate(r) if i < len(header)}


def _int(v, where):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        raise ContentError(f"{where}: ожидалось число, получено «{v}»")


class Content:
    QUIZ_MODULES = {"HAB": "01", "SHOP": "02", "MARK": "03"}

    def __init__(self, path: str):
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        self.errors: list[str] = []
        self.modules: dict[str, Module] = {}
        self.service: dict[str, Service] = {}
        self.menu_buttons: list[tuple[str, str]] = []
        self.cards: list[Card] = []
        self.tasks: list[Task] = []

        self._load_service(self._sheet(wb, "Служебные"))
        self._load_menu(self._sheet(wb, "Карта"))
        self._load_habits(self._sheet(wb, "01"))
        self._load_shop(self._sheet(wb, "02"))
        self._load_mark(self._sheet(wb, "03"))
        self._load_home(self._sheet(wb, "04"))
        self._load_tasks(self._sheet(wb, "05"))
        self._validate()
        if self.errors:
            raise ContentError("Ошибки в файле контента:\n - " + "\n - ".join(self.errors))

    # ---------- загрузка ----------
    @staticmethod
    def _sheet(wb, prefix):
        for name in wb.sheetnames:
            if name.startswith(prefix):
                return wb[name]
        raise ContentError(f"В файле нет листа, начинающегося с «{prefix}»")

    def _load_service(self, ws):
        for r in _rows(ws):
            self.service[r["Экран ID"]] = Service(
                r["Экран ID"], r.get("Текст сообщения", ""), _split_buttons(r.get("Кнопки", "")), r.get("NEXT", "")
            )

    def _load_menu(self, ws):
        for r in _rows(ws):
            if r["Экран ID"] == "MENU":
                self.menu_buttons.append((r["Кнопка / действие"], r["Следующий экран"]))

    def _group(self, ws, id_col):
        groups: dict[str, list[dict]] = {}
        for r in _rows(ws):
            groups.setdefault(r[id_col], []).append(r)
        return groups

    def _load_habits(self, ws):
        qs = []
        for qid, rows in self._group(ws, "Экран ID").items():
            q = Question(qid, _int(rows[0]["№"], qid), "", rows[0]["Вопрос"])
            for r in rows:
                q.options.append(Option(r["Вариант"], r["Текст кнопки"], _int(r["Баллы"], qid)))
            qs.append(q)
        self.modules["HAB"] = Module("HAB", qs)

    def _load_shop(self, ws):
        qs = []
        for qid, rows in self._group(ws, "ID").items():
            q = Question(qid, _int(rows[0]["№"], qid), rows[0]["Название"], rows[0]["Ситуация"])
            for r in rows:
                q.options.append(Option(
                    r["Вариант"], r["Кнопка"], 0, r["Реакция Ростика"], r["Пояснение"], r["Экосовет"],
                    r["Рекомендуемый"].lower() == "да"))
            qs.append(q)
        self.modules["SHOP"] = Module("SHOP", qs)

    def _load_mark(self, ws):
        qs = []
        for qid, rows in self._group(ws, "ID").items():
            q = Question(qid, _int(rows[0]["№"], qid), rows[0]["Название"], rows[0]["Вопрос"])
            for r in rows:
                q.options.append(Option(r["Вариант"], r["Кнопка"], _int(r["Баллы"], qid),
                                        explanation=r["Объяснение после ответа"]))
            qs.append(q)
        self.modules["MARK"] = Module("MARK", qs)

    def _load_home(self, ws):
        for r in _rows(ws):
            self.cards.append(Card(r["ID"], _int(r["№"], r["ID"]), r["Категория"], r["Название"], r["Основной текст"],
                                   r["Экологическая польза"], r["Возможная экономия"], r["Совет Ростика"],
                                   _split_buttons(r["Кнопки"])))

    def _load_tasks(self, ws):
        for r in _rows(ws):
            self.tasks.append(Task(r["ID"], _int(r["№"], r["ID"]), r["Категория"], r["Задание"], r["Дней (до)"],
                                   r["Инструкция"], r["Вопрос для размышления"], _split_buttons(r["Кнопки"])))

    # ---------- проверки ----------
    def _validate(self):
        for key, m in self.modules.items():
            if len(m.questions) != 10:
                self.errors.append(f"{key}: найдено {len(m.questions)} вопросов, нужно 10")
            for q in m.questions:
                if len(q.options) != 3:
                    self.errors.append(f"{q.id}: {len(q.options)} вариантов ответа вместо 3")
        if len(self.cards) != 10:
            self.errors.append(f"Экология дома: {len(self.cards)} карточек, нужно 10")
        if len(self.tasks) != 10:
            self.errors.append(f"Экозадания: {len(self.tasks)} заданий, нужно 10")
        for sid in ["START", "ABOUT", "HAB_INTRO", "SHOP_INTRO", "MARK_INTRO", "HOME_INTRO", "TASK_INTRO",
                    "SHOP_RESULT", "HOME_TRY", "HOME_DONE", "TASK_ACTIVE", "TASK_FEEDBACK",
                    "TASK_DONE_EASY", "TASK_DONE_MID", "TASK_DONE_HARD"]:
            if sid not in self.service:
                self.errors.append(f"Нет служебного текста {sid}")
        for mod in ("HAB", "MARK"):
            for sc in range(0, self.modules[mod].max_score + 1):
                if not self.result_id(mod, sc):
                    self.errors.append(f"{mod}: нет итогового текста для суммы баллов {sc}")
        if not self.menu_buttons:
            self.errors.append("В «Карта навигации» нет кнопок главного меню")

    # ---------- доступ ----------
    def result_id(self, mod: str, score: int) -> str | None:
        plain = None
        for sid in self.service:
            if not sid.startswith(f"{mod}_RESULT"):
                continue
            m = re.search(r"_(\d+)_(\d+)$", sid)
            if m:
                if int(m.group(1)) <= score <= int(m.group(2)):
                    return sid
            else:
                plain = sid
        return plain if mod == "SHOP" else None

    @property
    def home_categories(self) -> list[str]:
        return list(dict.fromkeys(c.category for c in self.cards))

    @property
    def task_categories(self) -> list[str]:
        return list(dict.fromkeys(t.category for t in self.tasks))

    def card(self, cid):
        return next((c for c in self.cards if c.id == cid), None)

    def task(self, tid):
        return next((t for t in self.tasks if t.id == tid), None)
