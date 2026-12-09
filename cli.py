"""Консольный тест без ВК: python cli.py  (вводите номер кнопки или текст; q — выход)"""
from content import Content
from engine import Engine
from storage import Storage

engine = Engine(Content("content/EkoNavigator_Rostik_content.xlsx"), Storage(":memory:"))
uid, buttons = 1, []


def show(replies):
    global buttons
    for r in replies:
        print("\n🌿", r.text)
        buttons = [b for row in r.rows for b in row]
        for i, b in enumerate(buttons, 1):
            print(f"   [{i}] {b.label}")


show(engine.handle(uid, "начать"))
while True:
    s = input("\n> ").strip()
    if s == "q":
        break
    if s.isdigit() and 1 <= int(s) <= len(buttons):
        show(engine.handle(uid, buttons[int(s) - 1].label, buttons[int(s) - 1].payload))
    else:
        show(engine.handle(uid, s))
