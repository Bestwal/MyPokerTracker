from http.server import BaseHTTPRequestHandler, HTTPServer
import html
import json
import logging
import os
from threading import Thread
import time
from urllib.parse import parse_qs, urlparse
from config import HERE, PORT
from database.db import import_path, recalculate_derived
from web.dashboard import dashboard_view
from web.hands_page import hand_view, hands_view
from web.layout import build_url, render_page
from web.sessions_page import sessions_view

job = {"active": False, "message": ""}


def _open_file_dialog(mode="file"):
    """Открывает стандартное окно Windows для выбора .zip/.txt файла или папки с раздачами."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()
        if mode == "dir":
            selected = filedialog.askdirectory(
                title="Выберите папку с раздачами (например, D:\\Exported_Hands)",
                initialdir="D:\\" if os.path.exists("D:\\") else os.path.expanduser("~"),
            )
        else:
            selected = filedialog.askopenfilename(
                title="Выберите .zip архив из PokerCraft или .txt файл с раздачами",
                initialdir="D:\\Exported_Hands" if os.path.exists("D:\\Exported_Hands") else os.path.join(os.path.expanduser("~"), "Downloads"),
                filetypes=[
                    ("Архивы и раздачи (*.zip, *.txt)", "*.zip *.txt"),
                    ("ZIP-архивы (*.zip)", "*.zip"),
                    ("Текстовые файлы (*.txt)", "*.txt"),
                    ("Все файлы (*.*)", "*.*"),
                ],
            )
        root.destroy()
        return selected or ""
    except Exception:
        logging.exception("Не удалось открыть диалог выбора файла/папки")
        return ""


def run_job(action, path):
    def progress(message):
        job["message"] = message

    start = time.monotonic()
    try:
        if action == "recalc_ev":
            updated, rejected = recalculate_derived(progress)
            message = f"Пересчитано раздач: {updated:,} · не удалось разобрать: {rejected:,}"
        else:
            files, seen, new, duplicates, rejected, unreadable = import_path(path, progress)
            message = (
                f"Файлов: {files:,} · раздач: {seen:,} · новых: {new:,} · "
                f"дубликатов: {duplicates:,} · отклонено: {rejected:,} · файлов с ошибкой чтения: {unreadable:,}"
                if files else "Файлы .txt или .zip по этому пути не найдены"
            )
        progress(f"{message} ({time.monotonic() - start:.2f} сек)")
    except Exception:
        logging.exception("Ошибка фоновой операции")
        progress("Операция завершилась с ошибкой. Подробности в консоли.")
    finally:
        job["active"] = False


class TrackerHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, code=200, loc=None, content_type="text/html; charset=utf-8"):
        self.send_response(code)
        if loc:
            self.send_header("Location", loc)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/pick":
            mode = q.get("mode", ["file"])[0]
            chosen = _open_file_dialog(mode)
            self.reply(
                json.dumps({"path": chosen}, ensure_ascii=False),
                content_type="application/json; charset=utf-8",
            )
        elif u.path == "/sessions":
            self.reply(sessions_view(q))
        elif u.path == "/hands":
            self.reply(hands_view(q))
        elif u.path == "/hand":
            self.reply(hand_view(q.get("id", [""])[0], q.get("back", ["/hands"])[0]))
        elif u.path == "/progress":
            if job["active"]:
                self.reply(render_page(
                    "<p role='status'>%s</p><script>setTimeout(() => location.reload(), 1500)</script>"
                    % html.escape(job["message"])
                ))
            else:
                filters = {
                    key: q.get(key, [""])[0]
                    for key in ("room", "hero", "period", "date_from", "date_to", "unit", "stake", "matrix", "sort", "dir")
                }
                self.reply("", 303, build_url("/", msg=job["message"], **filters))
        else:
            unit = q.get("unit", ["$"])[0]
            if unit not in ("$", "bb"):
                unit = "$"
            period = q.get("period", ["24h"])[0]
            room = q.get("room", [""])[0]
            hero = q.get("hero", [""])[0]
            stake = q.get("stake", [""])[0]
            matrix = q.get("matrix", [""])[0]
            date_from = q.get("date_from", [""])[0]
            date_to = q.get("date_to", [""])[0]
            sort_by = q.get("sort", ["stake"])[0]
            sort_dir = q.get("dir", ["desc"])[0]
            self.reply(
                dashboard_view(
                    q.get("msg", [""])[0], unit, period, room, hero, stake, matrix,
                    date_from, date_to, sort_by=sort_by, sort_dir=sort_dir
                )
            )

    def do_POST(self):
        if urlparse(self.path).path != "/import":
            self.reply("", 404)
            return
        data = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        action = data.get("action", ["import"])[0]
        if action not in ("import", "recalc_ev"):
            self.reply("", 400)
            return
        if not job["active"]:
            path = os.path.expanduser(data.get("path", ["hands"])[0].strip().strip('"'))
            if not os.path.isabs(path):
                path = os.path.join(HERE, path)
            job.update(active=True, message="Подготовка…")
            Thread(target=run_job, args=(action, path), daemon=True).start()
        filters = {
            key: data.get(key, [""])[0]
            for key in ("room", "hero", "period", "date_from", "date_to", "unit", "stake", "matrix", "sort", "dir")
        }
        self.reply("", 303, build_url("/progress", **filters))


def run_server():
    HTTPServer(("127.0.0.1", PORT), TrackerHandler).serve_forever()
