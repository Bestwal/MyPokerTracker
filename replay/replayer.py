import html
import json
from replay.parser import build_replay_data
from replay.share_card import SHARE_CARD_HTML
from replay.template import REPLAYER_TEMPLATE


def render_replayer_html(hand_row, back_url="/hands"):
    data = build_replay_data(hand_row)
    if not data:
        return "<p>Не удалось построить реплеер для этой раздачи.</p><pre>%s</pre>" % html.escape(hand_row["raw"] or "")

    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    raw_escaped = html.escape(hand_row["raw"] or "")

    return (
        REPLAYER_TEMPLATE
        .replace("__BACK_URL__", html.escape(back_url, quote=True))
        .replace("__RAW_HAND__", raw_escaped)
        .replace("__PAYLOAD__", payload)
        + SHARE_CARD_HTML
    )
