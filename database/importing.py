from contextlib import closing
import glob
import os
import re
import zipfile
from config import HAND_KEYS
from database.schema import DERIVED_VERSION, connect_db
from rooms.ggpoker import extract_hand_id, parse_ggpoker_hand
from rooms.pokerking import extract_pk_hand_id, parse_pokerking_hand

SPLIT_HANDS_RE = re.compile(r"(?m)^(?=(?:Poker|PokerStars) Hand #|Hand #\d+\s*-)")


def _parse_any_hand(chunk, calculate_ev=True):
    s = (chunk or "").lstrip()
    if s.startswith("Hand #"):
        return parse_pokerking_hand(s, calculate_ev=calculate_ev)
    if s.startswith(("Poker Hand #", "PokerStars Hand #")):
        return parse_ggpoker_hand(s, calculate_ev=calculate_ev)
    return None


def _extract_any_hand_id(chunk):
    s = (chunk or "").lstrip()
    if s.startswith("Hand #"):
        return extract_pk_hand_id(s)
    return extract_hand_id(s)


def recalculate_derived(progress=None):
    columns = ("vpip", "pfr", "tb", "tbo", "f3", "f3o", "flop", "sd", "won", "net", "rake", "jp_fee", "cd_fee",
               "cbf_ip", "cbf_ip_o", "cbf_oop", "cbf_oop_o",
               "cbt_ip", "cbt_ip_o", "cbt_oop", "cbt_oop_o", "ev_net",
               "combo", "opp_combos", "stake_key", "allin_marked")
    with closing(connect_db()) as c:
        candidates = c.execute(
            "SELECT id, raw FROM hands WHERE derived_version < ?", (DERIVED_VERSION,)
        ).fetchall()
        updates = []
        unavailable = 0
        for index, row in enumerate(candidates, 1):
            try:
                parsed = _parse_any_hand(row["raw"] or "", calculate_ev=True)
            except ValueError:
                parsed = None
            if parsed:
                updates.append(
                    tuple(parsed.get(key) for key in columns) + (DERIVED_VERSION, row["id"])
                )
            else:
                unavailable += 1
            if progress and index % 100 == 0:
                progress(f"Пересчёт раздач: {index:,}/{len(candidates):,}")
        assignments = ", ".join(f"{key}=?" for key in columns)
        c.executemany(
            f"UPDATE hands SET {assignments}, derived_version=? WHERE id=?",
            updates,
        )
        c.commit()
        return len(updates), unavailable


def _iter_hand_texts(path):
    if os.path.isfile(path):
        targets = [path]
    else:
        targets = (
            glob.glob(os.path.join(path, "**", "*.txt"), recursive=True)
            + glob.glob(os.path.join(path, "**", "*.zip"), recursive=True)
        )

    for target in targets:
        if target.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(target, "r") as zf:
                    for inner in zf.namelist():
                        if inner.lower().endswith(".txt") and not inner.endswith("/"):
                            try:
                                raw_bytes = zf.read(inner)
                                txt = raw_bytes.decode("utf-8-sig", errors="replace")
                                yield f"{os.path.basename(target)}:{inner}", txt
                            except Exception:
                                yield f"{os.path.basename(target)}:{inner}", None
            except (OSError, zipfile.BadZipFile):
                yield target, None
        else:
            try:
                with open(target, encoding="utf-8-sig") as fp:
                    yield target, fp.read()
            except (OSError, UnicodeError):
                yield target, None


def import_path(path, progress=None):
    path = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    sources = list(_iter_hand_texts(path))
    with closing(connect_db()) as c:
        c.execute("PRAGMA synchronous=OFF")
        c.execute("PRAGMA cache_size=-200000")
        c.execute("PRAGMA temp_store=MEMORY")

        existing_ids = {r[0] for r in c.execute("SELECT id FROM hands").fetchall()}
        seen = new = duplicates = rejected = unreadable = 0
        batch = []
        cols = HAND_KEYS + ["rake_v2", "derived_version"]
        sql = "INSERT OR IGNORE INTO hands (" + ",".join(cols) + ") VALUES (" + ",".join("?" * len(cols)) + ")"

        for index, (_, txt) in enumerate(sources, 1):
            if progress:
                progress(f"Импорт файлов: {index:,}/{len(sources):,}")
            if txt is None:
                unreadable += 1
                continue
            for part in SPLIT_HANDS_RE.split(txt):
                s = part.lstrip()
                if not s.startswith(("Poker Hand #", "PokerStars Hand #", "Hand #")):
                    continue
                seen += 1
                hid = _extract_any_hand_id(s)
                if hid and hid in existing_ids:
                    duplicates += 1
                    continue
                try:
                    h = _parse_any_hand(s, calculate_ev=True)
                except ValueError:
                    h = None
                if not h:
                    rejected += 1
                    continue
                existing_ids.add(h["id"])
                batch.append([h.get(k) for k in HAND_KEYS] + [1, DERIVED_VERSION])
                if len(batch) >= 2000:
                    new += c.executemany(sql, batch).rowcount
                    batch.clear()
        if batch:
            new += c.executemany(sql, batch).rowcount
        c.commit()
        c.execute("PRAGMA synchronous=NORMAL")
        return len(sources), seen, new, duplicates, rejected, unreadable
