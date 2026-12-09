"""Запуск: python tests/test_engine.py   (или pytest)"""
import os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from content import Content
from engine import Engine
from storage import Storage

PATH = os.path.join(os.path.dirname(__file__), "..", "content", "EkoNavigator_Rostik_content.xlsx")


class Sim:
    def __init__(self, uid=1):
        self.c = Content(PATH)
        self.e = Engine(self.c, Storage(":memory:"), random.Random(1))
        self.uid, self.last, self.all = uid, [], []

    def say(self, text):
        self.last = self.e.handle(self.uid, text); return self.last

    def press(self, part):
        for r in reversed(self.last):
            for row in r.rows:
                for b in row:
                    if part in b.label:
                        self.last = self.e.handle(self.uid, b.label, b.payload)
                        return self.last
        raise AssertionError(f"нет кнопки «{part}»; есть: {[b.label for r in self.last for row in r.rows for b in row]}")

    def text(self):
        return "\n".join(r.text for r in self.last)

    def answer(self, letter_original):
        """Нажать вариант по исходной букве (с учётом перемешивания)."""
        for row in self.last[-1].rows:
            for b in row:
                if b.payload.get("o") == letter_original:
                    self.last = self.e.handle(self.uid, b.label, b.payload); return
        raise AssertionError("нет варианта " + letter_original)


def test_habits_scores():
    for letter, lo, hi, needle in [("C", 0, 7, "зелёный путь"), ("B", 8, 14, "становятся частью"), ("A", 15, 20, "Осознанный выбор")]:
        s = Sim(); s.say("начать"); s.press("Открыть"); s.press("экопривычки"); s.press("Начать тест")
        for i in range(10):
            assert f"Вопрос {i+1} из 10" in s.text()
            s.answer(letter)
        assert needle in s.text(), s.text()
        assert f"{ {'C':0,'B':10,'A':20}[letter] } из 20" in s.text()


def test_habits_boundaries():
    for n_a, expected in [(3, "зелёный путь"), (4, "становятся частью"), (7, "становятся частью"), (8, "становятся частью")]:
        # n_a ответов A (по 2) + остальные C (0): суммы 6, 8, 14, 16
        s = Sim(); s.say("начать"); s.press("Открыть"); s.press("экопривычки"); s.press("Начать тест")
        for i in range(10):
            s.answer("A" if i < n_a else "C")
        score = n_a * 2
        exp = "зелёный путь" if score <= 7 else "становятся частью" if score <= 14 else "Осознанный выбор"
        assert exp in s.text(), (score, s.text())


def test_marketing_all_correct_and_restart_resets():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("Эко или маркетинг")
    s.press("Начать расследование")
    for i in range(10):
        s.answer("B")                       # верный вариант — всегда B в файле
        assert "Верно" in s.text()
        s.press("Показать итог" if i == 9 else "Дальше")
    assert "Эксперт" in s.text() and "10 из 10" in s.text()
    s.press("Повторить")
    assert "Вопрос 1 из 10" in s.text()
    for i in range(10):
        s.answer("A"); s.press("Показать итог" if i == 9 else "Дальше")
    assert "Начинающий" in s.text() and "0 из 10" in s.text()


def test_shop_no_points_and_reaction():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("Экопокупки"); s.press("Начать")
    for i in range(10):
        s.answer("A")
        assert "Экосовет" in s.text()
        s.press("Показать итог" if i == 9 else "Дальше")
    assert "Ты прошёл 10 ситуаций" in s.text() and "из" not in s.text().split("ситуаций")[1][:5]


def test_shuffle_keeps_letters_in_payload():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("Эко или маркетинг"); s.press("Начать")
    originals = {b.payload["o"] for b in s.last[-1].rows[0]}
    assert originals == {"A", "B", "C"}


def test_stale_and_double_press_do_not_break_state():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("экопривычки"); s.press("Начать тест")
    btn = s.last[-1].rows[0][0]
    s.e.handle(1, btn.label, btn.payload)            # ответ на вопрос 1
    r = s.e.handle(1, btn.label, btn.payload)        # повторное нажатие той же кнопки
    st = s.e.s.load(1)
    assert st["i"] == 1 and st["score"] == 2, st      # не засчитано дважды
    assert "Вопрос 2 из 10" in r[-1].text
    r = s.e.handle(1, "x", {"a": "nxt", "q": "SHOP_Q05"})   # чужая/старая кнопка
    assert s.e.s.load(1)["i"] == 1
    r = s.e.handle(1, "x", {"a": "zzz"})              # неизвестное действие
    assert r
    r = s.e.handle(1, "что-то произвольное")          # произвольный текст
    assert "Вопрос 2 из 10" in r[-1].text


def test_free_text_in_menu_and_commands():
    s = Sim()
    assert "Ростик" in s.say("привет")[0].text
    assert len(s.say("абракадабра")) == 2
    s.say("меню"); assert any("О проекте" in b.label for row in s.last[0].rows for b in row)


def test_home_flow():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("Экология дома"); s.press("Выбрать тему")
    s.press("Вода"); assert "совет 1 из 2" in s.text()
    s.press("Попробую"); assert "Отлично!" in s.text()
    s.press("Следующий"); assert "совет 2 из 2" in s.text()
    s.press("Уже делаю"); assert "Здорово!" in s.text()
    s.press("К темам"); assert "Выбери тему" in s.text()


def test_task_flow_and_persistence():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("Экопривычка недели"); s.press("Выбрать задание")
    s.press("по теме"); s.press("Осознанные покупки"); s.press("Сумка всегда со мной")
    assert "до 7 дн" in s.text()
    s.press("Берусь"); assert "Экозадание принято" in s.text()
    s.press("Меню"); assert "активное задание" in s.text()          # сохраняется
    s.e.s.load(1)
    s.press("Экопривычка недели"); s.press("Выбрать задание"); s.press("Моё активное")
    s.press("Я выполнил"); s.press("Не сразу")
    assert "Новые привычки" in s.text()
    assert s.e.s.get_active_task(1)[0] is None
    s.press("Меню"); assert "активное задание" not in s.text()
    # повторное подтверждение после закрытия не ломает состояние
    r = s.e.handle(1, "x", {"a": "tfb", "id": "TASK_T01", "l": "EASY"})
    assert "уже закрыто" in r[0].text


def test_random_task_and_delete_data():
    s = Sim(); s.say("начать"); s.press("Открыть"); s.press("Экопривычка недели"); s.press("Выбрать задание")
    s.press("Случайное"); assert "🎯" in s.text()
    s.say("удалить мои данные"); assert "забыл" in s.text()
    assert s.e.s.load(1) == {}


def test_every_keyboard_fits_vk_limits():
    from vk import build_keyboard
    import json
    s = Sim(); s.say("начать")
    seen = 0
    def check(replies):
        nonlocal seen
        for r in replies:
            kb = json.loads(build_keyboard(r.rows)); assert len(kb["buttons"]) <= 10
            for row in kb["buttons"]:
                assert len(row) <= 4
                for b in row:
                    assert len(b["action"]["label"]) <= 40 and len(b["action"]["payload"].encode()) <= 255
                    seen += 1
            assert len(r.text) <= 4096
    # пройти по всем экранам обходом в ширину
    q, visited = [(s.say("начать"))], set()
    stack = [("start", None)]
    import itertools
    def walk(replies, depth=0):
        check(replies)
        if depth > 40: return
        for r in replies:
            for row in r.rows:
                for b in row:
                    key = json.dumps(b.payload, sort_keys=True)
                    if key in visited: continue
                    visited.add(key)
                    walk(s.e.handle(1, b.label, b.payload), depth + 1)
    try:
        walk(s.say("начать"))
    except RecursionError:
        pass
    assert seen > 50


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("OK  ", name)
            except Exception as ex:
                fails += 1; print("FAIL", name, "->", repr(ex)[:400])
    sys.exit(1 if fails else 0)
