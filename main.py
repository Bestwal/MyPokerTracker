#!/usr/bin/env python3
"""Точка входа MyPokerTracker.
Запуск: python main.py -> откроется http://127.0.0.1:8766"""
from contextlib import closing
import os
import webbrowser
from config import HANDS_DIR, PORT
from database.db import connect_db
from web.server import run_server

if __name__ == "__main__":
    os.makedirs(HANDS_DIR, exist_ok=True)
    with closing(connect_db()):
        pass
    print("MyPokerTracker запущен: http://127.0.0.1:%d  (остановить: Ctrl+C)" % PORT)
    webbrowser.open("http://127.0.0.1:%d" % PORT)
    run_server()
