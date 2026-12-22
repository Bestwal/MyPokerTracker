from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import time
from urllib.parse import parse_qs, urlparse
from config import HERE, PORT
from database.db import import_path, recalculate_ev_only
from web.dashboard import dashboard_view
from web.hands_page import hand_view, hands_view
from web.layout import build_url
from web.sessions_page import sessions_view

class TrackerHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, code=200, loc=None):
        self.send_response(code)
        if loc:
            self.send_header("Location", loc)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/sessions":
            self.reply(sessions_view(q))
        elif u.path == "/hands":
            self.reply(hands_view(q))
        elif u.path == "/hand":
            self.reply(hand_view(q.get("id", [""])[0], q.get("back", ["/hands"])[0]))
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
            self.reply(dashboard_view(q.get("msg", [""])[0], unit, period, room, hero, stake, matrix, date_from, date_to))

    def do_POST(self):
        t0 = time.time()
        data = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        action = data.get("action", ["import"])[0]
        room = data.get("room", [""])[0]
        hero = data.get("hero", [""])[0]
        period = data.get("period", ["24h"])[0]
        date_from = data.get("date_from", [""])[0]
        date_to = data.get("date_to", [""])[0]
        if action == "recalc_ev":
            cand, upd = recalculate_ev_only()
            msg = "Пересчёт EV завершён (%d/%d all-in) за %.2f сек" % (upd, cand, time.time() - t0)
        else:
            path = data.get("path", ["hands"])[0]
            if not os.path.isabs(os.path.expanduser(path)):
                path = os.path.join(HERE, path)
            files, seen, new = import_path(path)
            msg = (
                ("Файлов: %d, раздач проверено: %d, новых: %d (за %.2f сек)" % (files, seen, new, time.time() - t0))
                if files
                else "Файлы .txt по этому пути не найдены"
            )
        self.reply("", 303, build_url("/", msg=msg, room=room, hero=hero, period=period, date_from=date_from, date_to=date_to))

def run_server():
    HTTPServer(("127.0.0.1", PORT), TrackerHandler).serve_forever()
