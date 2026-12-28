def stats_from_grouped_rows(g_rows):
    if not g_rows:
        return None
    n = sum(r[5] for r in g_rows)
    if not n:
        return None

    net_sum = sum(r[6] for r in g_rows)
    ev_diff = sum(r[7] for r in g_rows)
    rake_sum = sum(r[8] for r in g_rows)
    bb_net = sum(r[9] for r in g_rows)
    bb_ev = sum(r[10] for r in g_rows)
    bb_rake = sum(r[11] for r in g_rows)
    bb_sd = sum(r[12] for r in g_rows)
    bb_nsd = sum(r[13] for r in g_rows)

    vpip = sum(r[14] for r in g_rows)
    pfr = sum(r[15] for r in g_rows)
    tb = sum(r[16] for r in g_rows)
    tbo = sum(r[17] for r in g_rows)
    f3 = sum(r[18] for r in g_rows)
    f3o = sum(r[19] for r in g_rows)
    flop = sum(r[20] for r in g_rows)
    sd = sum(r[21] for r in g_rows)
    won_flop = sum(r[22] for r in g_rows)
    won_sd = sum(r[23] for r in g_rows)
    cbf_ip = sum(r[24] for r in g_rows)
    cbf_ip_o = sum(r[25] for r in g_rows)
    cbf_oop = sum(r[26] for r in g_rows)
    cbf_oop_o = sum(r[27] for r in g_rows)
    cbt_ip = sum(r[28] for r in g_rows)
    cbt_ip_o = sum(r[29] for r in g_rows)
    cbt_oop = sum(r[30] for r in g_rows)
    cbt_oop_o = sum(r[31] for r in g_rows)

    pc = lambda a, b: 100.0 * a / b if b else 0.0
    frequency_counts = {
        "vpip": (vpip, n), "pfr": (pfr, n),
        "tb": (tb, tbo), "f3": (f3, f3o),
        "cbf_ip": (cbf_ip, cbf_ip_o), "cbf_oop": (cbf_oop, cbf_oop_o),
        "cbt_ip": (cbt_ip, cbt_ip_o), "cbt_oop": (cbt_oop, cbt_oop_o),
        "wtsd": (sd, flop), "wwsf": (won_flop, flop), "wsd": (won_sd, sd),
    }
    return dict(
        frequency_counts=frequency_counts,
        n=n,
        net=net_sum,
        profit_ev=net_sum + ev_diff,
        rake=rake_sum,
        rake_bb100=bb_rake / n * 100.0,
        bb100=bb_net / n * 100.0,
        ev_bb100=bb_ev / n * 100.0,
        vpip=pc(vpip, n), pfr=pc(pfr, n), tb=pc(tb, tbo), f3=pc(f3, f3o),
        cbf_ip=pc(cbf_ip, cbf_ip_o), cbf_oop=pc(cbf_oop, cbf_oop_o),
        cbt_ip=pc(cbt_ip, cbt_ip_o), cbt_oop=pc(cbt_oop, cbt_oop_o),
        wtsd=pc(sd, flop), wwsf=pc(won_flop, flop), wsd=pc(won_sd, sd),
        sd_bb1000=bb_sd / n * 1000.0,
        nsd_bb1000=bb_nsd / n * 1000.0,
    )

def calculate_stats(rows):
    n = len(rows)
    if not n:
        return None

    is_tuple = isinstance(rows[0], tuple)
    net_sum = ev_diff = rake_sum = 0.0
    bb_net = bb_ev = bb_rake = bb_sd = bb_nsd = 0.0
    vpip = pfr = tb = tbo = f3 = f3o = flop = sd = won_flop = won_sd = 0
    cbf_ip = cbf_ip_o = cbf_oop = cbf_oop_o = 0
    cbt_ip = cbt_ip_o = cbt_oop = cbt_oop_o = 0

    if is_tuple:
        for r in rows:
            bb = r[1]
            net = r[4] or 0.0
            ev_v = r[23]
            rk = r[14] or 0.0
            fl = r[11] or 0
            s_d = r[12] or 0
            wn = r[13] or 0

            net_sum += net
            if ev_v is not None:
                ev_diff += ev_v - net
            rake_sum += rk

            if bb:
                inv_bb = 1.0 / bb
                bb_net += net * inv_bb
                bb_ev += (ev_v if ev_v is not None else net) * inv_bb
                bb_rake += rk * inv_bb
                if s_d:
                    bb_sd += net * inv_bb
                else:
                    bb_nsd += net * inv_bb

            vpip += r[5] or 0
            pfr += r[6] or 0
            tb += r[7] or 0
            tbo += r[8] or 0
            f3 += r[9] or 0
            f3o += r[10] or 0
            flop += fl
            sd += s_d
            if fl:
                won_flop += wn
            if s_d:
                won_sd += wn
            cbf_ip += r[15] or 0
            cbf_ip_o += r[16] or 0
            cbf_oop += r[17] or 0
            cbf_oop_o += r[18] or 0
            cbt_ip += r[19] or 0
            cbt_ip_o += r[20] or 0
            cbt_oop += r[21] or 0
            cbt_oop_o += r[22] or 0
    else:
        for r in rows:
            bb = r["bb"]
            net = r["net"] or 0.0
            ev_v = r["ev_net"]
            rk = r["rake"] or 0.0
            fl = r["flop"] or 0
            s_d = r["sd"] or 0
            wn = r["won"] or 0

            net_sum += net
            if ev_v is not None:
                ev_diff += ev_v - net
            rake_sum += rk

            if bb:
                inv_bb = 1.0 / bb
                bb_net += net * inv_bb
                bb_ev += (ev_v if ev_v is not None else net) * inv_bb
                bb_rake += rk * inv_bb
                if s_d:
                    bb_sd += net * inv_bb
                else:
                    bb_nsd += net * inv_bb

            vpip += r["vpip"] or 0
            pfr += r["pfr"] or 0
            tb += r["tb"] or 0
            tbo += r["tbo"] or 0
            f3 += r["f3"] or 0
            f3o += r["f3o"] or 0
            flop += fl
            sd += s_d
            if fl:
                won_flop += wn
            if s_d:
                won_sd += wn
            cbf_ip += r["cbf_ip"] or 0
            cbf_ip_o += r["cbf_ip_o"] or 0
            cbf_oop += r["cbf_oop"] or 0
            cbf_oop_o += r["cbf_oop_o"] or 0
            cbt_ip += r["cbt_ip"] or 0
            cbt_ip_o += r["cbt_ip_o"] or 0
            cbt_oop += r["cbt_oop"] or 0
            cbt_oop_o += r["cbt_oop_o"] or 0

    pc = lambda a, b: 100.0 * a / b if b else 0.0
    frequency_counts = {
        "vpip": (vpip, n), "pfr": (pfr, n),
        "tb": (tb, tbo), "f3": (f3, f3o),
        "cbf_ip": (cbf_ip, cbf_ip_o), "cbf_oop": (cbf_oop, cbf_oop_o),
        "cbt_ip": (cbt_ip, cbt_ip_o), "cbt_oop": (cbt_oop, cbt_oop_o),
        "wtsd": (sd, flop), "wwsf": (won_flop, flop), "wsd": (won_sd, sd),
    }
    return dict(
        frequency_counts=frequency_counts,
        n=n,
        net=net_sum,
        profit_ev=net_sum + ev_diff,
        rake=rake_sum,
        rake_bb100=bb_rake / n * 100.0,
        bb100=bb_net / n * 100.0,
        ev_bb100=bb_ev / n * 100.0,
        vpip=pc(vpip, n), pfr=pc(pfr, n), tb=pc(tb, tbo), f3=pc(f3, f3o),
        cbf_ip=pc(cbf_ip, cbf_ip_o), cbf_oop=pc(cbf_oop, cbf_oop_o),
        cbt_ip=pc(cbt_ip, cbt_ip_o), cbt_oop=pc(cbt_oop, cbt_oop_o),
        wtsd=pc(sd, flop), wwsf=pc(won_flop, flop), wsd=pc(won_sd, sd),
        sd_bb1000=bb_sd / n * 1000.0,
        nsd_bb1000=bb_nsd / n * 1000.0,
    )
