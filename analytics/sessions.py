from datetime import datetime
from analytics.stats import calculate_stats
from core.poker_math import is_rush_hand, stake_label

TS_FMT = "%Y/%m/%d %H:%M:%S"

def _parse_ts(ts_str):
    if not ts_str:
        return None
    try:
        return datetime.strptime(ts_str.strip(), TS_FMT)
    except ValueError:
        return None

def _format_duration(minutes):
    if minutes < 1:
        return "< 1 мин"
    h = minutes // 60
    m = minutes % 60
    if h:
        return "%d ч %02d мин" % (h, m)
    return "%d мин" % m

def hands_per_hour(count, duration_seconds):
    return round(count * 3600 / duration_seconds) if duration_seconds > 0 else None


def build_sessions(rows, gap_minutes=15):
    if not rows:
        return []

    sorted_rows = sorted(rows, key=lambda r: r["ts"] or "")
    buckets = []
    cur_bucket = []
    prev_dt = None

    for r in sorted_rows:
        dt = _parse_ts(r["ts"])
        if not cur_bucket:
            cur_bucket = [r]
        else:
            if dt and prev_dt and (dt - prev_dt).total_seconds() > gap_minutes * 60:
                buckets.append(cur_bucket)
                cur_bucket = [r]
            else:
                cur_bucket.append(r)
        if dt:
            prev_dt = dt

    if cur_bucket:
        buckets.append(cur_bucket)

    sessions = []
    for idx, chunk in enumerate(buckets, 1):
        st = calculate_stats(chunk)
        if not st:
            continue
        start_ts = chunk[0]["ts"] or ""
        end_ts = chunk[-1]["ts"] or ""
        dt_start = _parse_ts(start_ts)
        dt_end = _parse_ts(end_ts)
        duration_seconds = (dt_end - dt_start).total_seconds() if dt_start and dt_end else 0
        dur_min = round(duration_seconds / 60)

        stake_pairs = {(r["bb"] or 0.0, r["sb"] or 0.0, is_rush_hand(r["tbl"], r["id"])) for r in chunk if r["bb"]}
        stakes_list = [
            stake_label(sb_v, bb_v, "RushAndCash" if rush else "").replace(" NL Holdem", "")
            for bb_v, sb_v, rush in sorted(stake_pairs, key=lambda x: (x[0], x[1], x[2]), reverse=True)
        ]

        sessions.append({
            "num": idx,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "duration_seconds": duration_seconds,
            "duration_str": _format_duration(dur_min),
            "hands_per_hour": hands_per_hour(st["n"], duration_seconds),
            "stakes": ", ".join(stakes_list) if stakes_list else "—",
            "stats": st,
        })

    sessions.reverse()
    return sessions
