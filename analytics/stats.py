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
        # Индексы кортежа из query_dashboard_tuples:
        # 0:sb, 1:bb, 2:pos, 3:cards, 4:net, 5:vpip, 6:pfr, 7:tb, 8:tbo, 9:f3, 10:f3o,
        # 11:flop, 12:sd, 13:won, 14:rake, 15:cbf_ip, 16:cbf_ip_o, 17:cbf_oop, 18:cbf_oop_o,
        # 19:cbt_ip, 20:cbt_ip_o, 21:cbt_oop, 22:cbt_oop_o, 23:ev_net, 24:derived_version, 25:is_rush, 26:is_pk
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
        "vpip": (vpip, n),
        "pfr": (pfr, n),
        "tb": (tb, tbo),
        "f3": (f3, f3o),
        "cbf_ip": (cbf_ip, cbf_ip_o),
        "cbf_oop": (cbf_oop, cbf_oop_o),
        "cbt_ip": (cbt_ip, cbt_ip_o),
        "cbt_oop": (cbt_oop, cbt_oop_o),
        "wtsd": (sd, flop),
        "wwsf": (won_flop, flop),
        "wsd": (won_sd, sd),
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
        vpip=pc(vpip, n),
        pfr=pc(pfr, n),
        tb=pc(tb, tbo),
        f3=pc(f3, f3o),
        cbf_ip=pc(cbf_ip, cbf_ip_o),
        cbf_oop=pc(cbf_oop, cbf_oop_o),
        cbt_ip=pc(cbt_ip, cbt_ip_o),
        cbt_oop=pc(cbt_oop, cbt_oop_o),
        wtsd=pc(sd, flop),
        wwsf=pc(won_flop, flop),
        wsd=pc(won_sd, sd),
        sd_bb1000=bb_sd / n * 1000.0,
        nsd_bb1000=bb_nsd / n * 1000.0,
    )
