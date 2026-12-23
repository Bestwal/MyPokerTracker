def calculate_stats(rows):
    n = len(rows)
    if not n:
        return None
    s = lambda k: sum((r[k] or 0) for r in rows)
    pc = lambda a, b: 100 * a / b if b else 0.0
    flop, sd = s("flop"), s("sd")
    won_flop = sum(r["won"] for r in rows if r["flop"])
    won_sd = sum(r["won"] for r in rows if r["sd"])
    ev_rows = [r for r in rows if r["ev_net"] is not None]
    net_sum = s("net")
    profit_ev = net_sum + sum(r["ev_net"] - r["net"] for r in ev_rows)
    ev_bb100 = sum(((r["ev_net"] if r["ev_net"] is not None else r["net"]) / r["bb"]) for r in rows if r["bb"]) / n * 100
    frequency_counts = {
        "vpip": (s("vpip"), n), "pfr": (s("pfr"), n),
        "tb": (s("tb"), s("tbo")), "f3": (s("f3"), s("f3o")),
        "wtsd": (sd, flop), "wwsf": (won_flop, flop), "wsd": (won_sd, sd),
    }
    for key in ("cbf_ip", "cbf_oop", "cbt_ip", "cbt_oop"):
        frequency_counts[key] = (s(key), s(key + "_o"))
    return dict(
        frequency_counts=frequency_counts,
        n=n,
        net=net_sum,
        profit_ev=profit_ev,
        rake=s("rake"),
        rake_bb100=(sum((r["rake"] or 0) / r["bb"] for r in rows if r["bb"]) / n * 100),
        bb100=sum(r["net"] / r["bb"] for r in rows if r["bb"]) / n * 100,
        ev_bb100=ev_bb100,
        vpip=pc(s("vpip"), n),
        pfr=pc(s("pfr"), n),
        tb=pc(s("tb"), s("tbo")),
        f3=pc(s("f3"), s("f3o")),
        cbf_ip=pc(s("cbf_ip"), s("cbf_ip_o")),
        cbf_oop=pc(s("cbf_oop"), s("cbf_oop_o")),
        cbt_ip=pc(s("cbt_ip"), s("cbt_ip_o")),
        cbt_oop=pc(s("cbt_oop"), s("cbt_oop_o")),
        wtsd=pc(sd, flop),
        wwsf=pc(won_flop, flop),
        wsd=pc(won_sd, sd),
        sd_bb1000=sum((r["net"] / r["bb"]) for r in rows if r["sd"] and r["bb"]) / n * 1000,
        nsd_bb1000=sum((r["net"] / r["bb"]) for r in rows if not r["sd"] and r["bb"]) / n * 1000,
    )
