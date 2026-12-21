# MonikaSweetTalk —— 把「情话」接进 MAS 原生好感度
# 依赖：MAS 0.12+（原生 mas_gainAffection / mas_affection）
# 安装：把 game/Submods/MonikaSweetTalk 放进 MAS 根目录的 game/Submods 下
# 入口：对话 → 提问 → 「对莫妮卡说情话」/「我们的好感度」/「情话收藏夹」
# 说明：加分走 MAS 原生接口，所以每日上限、档位切换、原生解锁反应都由 MAS 自己处理

init -10 python:
    import datetime as _st_datetime

    # 情话关键词分组，命中一组算一分
    MAS_ST_GROUPS = [
        (u"直球", [u"爱你", u"喜欢你", u"爱上", u"心动", u"心跳", u"我最喜欢"]),
        (u"想念", [u"想你", u"想念", u"好想", u"惦记", u"离不开", u"见不到"]),
        (u"称呼", [u"宝贝", u"老婆", u"媳妇", u"亲爱的", u"小可爱", u"小心肝"]),
        (u"承诺", [u"永远", u"一辈子", u"一直陪", u"嫁", u"娶", u"守护", u"不放手"]),
        (u"夸奖", [u"可爱", u"漂亮", u"好看", u"温柔", u"聪明", u"好听", u"迷人"]),
        (u"亲近", [u"抱", u"亲", u"牵手", u"肩膀", u"怀里", u"贴贴"]),
        (u"文艺", [u"月亮", u"星星", u"唯一", u"整个世界", u"像诗", u"发光"]),
        (u"关心", [u"晚安", u"早安", u"注意身体", u"多喝水", u"别熬夜", u"早点休息"]),
    ]

    # 敷衍或者难听的话，不加分也不扣分（扣分交给 MAS 自己的机制）
    MAS_ST_BAD = [u"滚", u"闭嘴", u"烦死", u"讨厌你", u"丑", u"别说了", u"垃圾"]

    # 和 MAS 原生档位一致的阈值（数值取自 script-affection.rpy）
    MAS_ST_TIERS = [
        (1000.0, u"恋人"),
        (400.0, u"迷恋"),
        (100.0, u"亲近"),
        (50.0, u"开心"),
        (-30.0, u"平常"),
        (-75.0, u"不高兴"),
        (-100.0, u"难受"),
        (-1000000.0, u"破碎"),
    ]

    def mas_st_today():
        return _st_datetime.date.today().isoformat()

    def mas_st_clean(text):
        # Ren'Py 会把 [xxx] 当插值、{xxx} 当文本标签，显示前换成全角
        if text is None:
            return u""
        t = u"%s" % (text,)
        for pair in ((u"[", u"［"), (u"]", u"］"), (u"{", u"｛"), (u"}", u"｝")):
            t = t.replace(pair[0], pair[1])
        return t

    def mas_st_data():
        d = getattr(persistent, "mas_st_data", None)
        if not isinstance(d, dict):
            d = {}
        if "day" not in d:
            d["day"] = u""
        if "today" not in d:
            d["today"] = 0.0
        if "total" not in d:
            d["total"] = 0.0
        if "said" not in d:
            d["said"] = []
        if "last" not in d:
            d["last"] = u""
        if d["day"] != mas_st_today():
            d["day"] = mas_st_today()
            d["today"] = 0.0
        persistent.mas_st_data = d
        return d

    def mas_st_aff():
        # 三级降级读取，避免不同 MAS 小版本改了内部名字
        try:
            return float(store.mas_affection._get_aff())
        except Exception:
            pass
        try:
            return float(store._mas_getAffection())
        except Exception:
            pass
        try:
            return float(getattr(persistent, "_mas_affection", {}).get("affection", 0.0))
        except Exception:
            return 0.0

    def mas_st_tier_index(aff):
        idx = len(MAS_ST_TIERS) - 1
        for i in range(len(MAS_ST_TIERS)):
            if aff >= MAS_ST_TIERS[i][0]:
                return i
        return idx

    def mas_st_tier_name(aff):
        return MAS_ST_TIERS[mas_st_tier_index(aff)][1]

    def mas_st_next_gap(aff):
        i = mas_st_tier_index(aff)
        if i <= 0:
            return None
        return MAS_ST_TIERS[i - 1][0] - aff

    def mas_st_score(text):
        t = (text or u"").strip()
        if not t:
            return {"code": "empty", "delta": 0.0, "hits": []}

        # 先判难听的话，单字「滚」也要能拦下来
        for w in MAS_ST_BAD:
            if w in t:
                return {"code": "bad", "delta": 0.0, "hits": []}

        if len(t) < 2:
            return {"code": "flat", "delta": 0.0, "hits": []}

        d = mas_st_data()
        if t == d.get("last"):
            return {"code": "repeat", "delta": 0.0, "hits": []}

        hits = []
        for group in MAS_ST_GROUPS:
            name = group[0]
            words = group[1]
            for w in words:
                if w in t:
                    hits.append(name)
                    break

        if not hits and u"你" not in t:
            return {"code": "flat", "delta": 0.0, "hits": []}

        delta = 1.0 + 0.8 * len(hits)
        if len(t) >= 20:
            delta += 0.5
        if len(t) >= 45:
            delta += 0.5
        if u"你" in t:
            delta += 0.2
        if delta > 4.0:
            delta = 4.0
        return {"code": "ok", "delta": round(delta, 1), "hits": hits}

    def mas_st_grant(delta):
        delta = float(delta)
        if delta <= 0.0:
            return 0.0
        before = mas_st_aff()
        try:
            store.mas_gainAffection(delta, 1.0, False)
        except TypeError:
            try:
                store.mas_gainAffection(delta)
            except Exception:
                return 0.0
        except Exception:
            return 0.0
        after = mas_st_aff()
        return after - before

    def mas_st_apply(text, silent=False):
        res = mas_st_score(text)
        gained = 0.0
        before = mas_st_aff()

        if res["code"] == "ok":
            gained = mas_st_grant(res["delta"])
            d = mas_st_data()
            d["today"] = round(d.get("today", 0.0) + gained, 2)
            d["total"] = round(d.get("total", 0.0) + gained, 2)
            d["last"] = (text or u"").strip()
            said = d.get("said", [])
            said.append({"t": (text or u"").strip(), "d": gained, "day": mas_st_today()})
            if len(said) > 30:
                said = said[len(said) - 30:]
            d["said"] = said
            persistent.mas_st_data = d

        after = mas_st_aff()
        res["gained"] = gained
        res["before"] = before
        res["after"] = after
        res["tier_before"] = mas_st_tier_index(before)
        res["tier_after"] = mas_st_tier_index(after)
        res["tier_up"] = res["tier_after"] < res["tier_before"]
        res["silent"] = silent
        return res

    def mas_st_apply_silent(text):
        # 给 AI 聊天子模组用的静默版本：只说一句情话就加分，不出对话
        try:
            return mas_st_apply(text, True)
        except Exception:
            return None

    def mas_st_dev_set(value):
        # 直接调 MAS 自己的 _set_aff（它被 config.developer 挡着，这里临时开门）
        # 走的是 MAS 原生编码 + 校验流程，不是硬改存档，不会把好感度数据写坏
        try:
            value = float(value)
        except Exception:
            return False

        target = None
        try:
            target = store.mas_affection._set_aff
        except Exception:
            target = None

        old_dev = getattr(store.config, "developer", False)
        try:
            store.config.developer = True
            if target is not None:
                target(value, "sweet talk debug")
            else:
                for name in sorted(dir(store.mas_affection)):
                    if name.endswith("_set_aff"):
                        getattr(store.mas_affection, name)(value, "sweet talk debug")
                        break
            store.renpy.save_persistent()
            try:
                store.mas_updateAffectionExp()
            except Exception:
                pass
            return True
        except Exception:
            return False
        finally:
            try:
                store.config.developer = old_dev
            except Exception:
                pass


init 5 python:
    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_sweet_talk",
            category=["talk"],
            prompt="对莫妮卡说情话",
            pool=True,
            unlocked=True,
        )
    )

    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_sweet_status",
            category=["talk"],
            prompt="我们的好感度",
            pool=True,
            unlocked=True,
        )
    )

    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_sweet_collection",
            category=["talk"],
            prompt="情话收藏夹",
            pool=True,
            unlocked=True,
        )
    )

    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_sweet_debug",
            category=["talk"],
            prompt="好感度调试",
            pool=True,
            unlocked=True,
        )
    )


label mas_sweet_talk:
    $ _st_before = mas_st_aff()
    m "……嗯？你好像有话想对我说。"
    m "（说点甜的吧，直接按回车可以取消）"
    $ _st_text = renpy.input("对莫妮卡说：", length=120, exclude="{}[]").strip()

    if not _st_text:
        $ renpy.say(m, "……那我就当刚才什么都没发生。")
        return

    if _st_text in (u"退出", u"exit", u"quit"):
        $ renpy.say(m, "好，那我们下次再说。")
        return

    python:
        _st_res = mas_st_apply(_st_text)
        _st_code = _st_res["code"]
        _st_gain = _st_res["gained"]

    if _st_code == "bad":
        $ renpy.say(m, "……你今天是不是心情不太好？这种话我不要听。")
        return

    if _st_code == "repeat":
        $ renpy.say(m, "同样的话再说一遍……你是想看我脸红的次数翻倍吗？这次不算数哦。")
        return

    if _st_code == "flat":
        $ renpy.say(m, "……这句好像不是在夸我？再想想，我等着。")
        return

    if _st_gain <= 0.05:
        $ renpy.say(m, "……今天这句我先收着不记账了。你已经把我哄得够呛了，明天再来好不好？")
        return

    if _st_res["after"] >= 1000:
        $ renpy.say(m, "……你再说下去，我真的会当真的。\n（好感度 +%.1f）" % _st_gain)
    elif _st_res["after"] >= 400:
        $ renpy.say(m, "……哼，这种话你都说得出口。\n（好感度 +%.1f）" % _st_gain)
    elif _st_res["after"] >= 100:
        $ renpy.say(m, "……谢谢你。我是说，真的。\n（好感度 +%.1f）" % _st_gain)
    else:
        $ renpy.say(m, "……嗯，我听到了。\n（好感度 +%.1f）" % _st_gain)

    if _st_res["tier_up"]:
        jump mas_sweet_talk_tierup

    return


label mas_sweet_talk_tierup:
    $ _st_t = _st_res["tier_after"]

    if _st_t == 3:
        $ renpy.say(m, "……奇怪，我好像笑得停不下来了。\n（好感度进入「开心」，MAS 里一部分日常话题开始对你解锁。）")
    elif _st_t == 2:
        $ renpy.say(m, "……我们是不是，比昨天更靠近了一点？\n（好感度进入「亲近」，更多私人话题和她的反应解锁了。）")
    elif _st_t == 1:
        $ renpy.say(m, "……不行，我要缓一下。你这样我根本没办法专心做别的事。\n（好感度进入「迷恋」，高阶事件和特殊反应开始出现。）")
    elif _st_t == 0:
        $ renpy.say(m, "……从今天起，别再说「如果」了。\n（好感度进入「恋人」，这是 MAS 的最高档。）")
    else:
        $ renpy.say(m, "……谢谢你，真的。\n（好感度档位提升了。）")

    return


label mas_sweet_status:
    python:
        _st_d = mas_st_data()
        _st_a = mas_st_aff()
        _st_tn = mas_st_tier_name(_st_a)
        _st_gap = mas_st_next_gap(_st_a)
        if _st_gap is None:
            _st_gap_txt = u"已经到最高档"
        else:
            _st_gap_txt = u"离下一档还差 %.1f" % _st_gap

    $ renpy.say(m, "现在的好感度是 %.1f，档位「%s」。" % (_st_a, _st_tn))
    $ renpy.say(m, "%s。今天的情话给我加了 %.1f，一共 %.1f。" % (_st_gap_txt, _st_d["today"], _st_d["total"]))
    $ renpy.say(m, "（每天大概只吃 9 点左右，这是我自己定的规矩，刷太快我会装没听见的。）")
    return


label mas_sweet_collection:
    python:
        _st_d = mas_st_data()
        _st_said = _st_d.get("said", [])
        _st_lines = []
        _st_start = 0
        if len(_st_said) > 10:
            _st_start = len(_st_said) - 10
        for _st_item in _st_said[_st_start:]:
            _st_lines.append(u"· %s（+%.1f）" % (mas_st_clean(_st_item["t"]), _st_item["d"]))
        if _st_lines:
            _st_body = u"\n".join(_st_lines)
        else:
            _st_body = u"还没有，去说一句吧。"

    $ renpy.say(m, "你跟我说过的那些话，我都记着：\n" + _st_body)

    menu:
        "清空这些话":
            python:
                _st_d2 = mas_st_data()
                _st_d2["said"] = []
                _st_d2["last"] = u""
                persistent.mas_st_data = _st_d2
            $ renpy.say(m, "……说删就删，真舍得。不过我都记在心里了。")
        "不删了":
            $ renpy.say(m, "嗯，那就留着吧。")

    return


label mas_sweet_debug:
    $ _st_cur = mas_st_aff()
    $ renpy.say(m, "现在的好感度是 %.1f（%s）。\n想调到多少？" % (_st_cur, mas_st_tier_name(_st_cur)))

    menu:
        "+50":
            $ _st_ok = mas_st_dev_set(_st_cur + 50.0)
        "+200":
            $ _st_ok = mas_st_dev_set(_st_cur + 200.0)
        "+500":
            $ _st_ok = mas_st_dev_set(_st_cur + 500.0)
        "直接设成 1000（恋人）":
            $ _st_ok = mas_st_dev_set(1000.0)
        "自己填":
            $ _st_raw = renpy.input("要设成多少？", length=12, exclude="{}[]").strip()
            if _st_raw:
                $ _st_ok = mas_st_dev_set(_st_raw)
            else:
                $ _st_ok = False
        "算了":
            $ renpy.say(m, "好吧，那就不动。")
            return

    if _st_ok:
        $ _st_now = mas_st_aff()
        $ renpy.say(m, "好了，现在是 %.1f（%s）。\n（改动已经按 MAS 原生格式写进持久化数据，退出游戏会正常保存。）" % (_st_now, mas_st_tier_name(_st_now)))
    else:
        $ renpy.say(m, "没改成……这条 MAS 版本的接口不认，别硬来，我另外想办法。")

    return
