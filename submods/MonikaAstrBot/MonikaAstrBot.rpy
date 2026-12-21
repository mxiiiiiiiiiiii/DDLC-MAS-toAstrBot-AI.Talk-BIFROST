# MonikaAstrBot —— 让 MAS 里的莫妮卡接入 AstrBot
# 依赖：mas-llm-bridge 在 http://127.0.0.1:8765 运行
# 安装：把 game 文件夹合并进 MAS 根目录，重启游戏两次
# 入口：对话 → 提问 → “和莫妮卡聊聊天”

init -10 python:
    import json as _ab_json
    try:
        import threading as _ab_threading
    except ImportError:
        _ab_threading = None

    # python3 用 urllib.request，python2（MAS 的 Ren'Py 6.99）用 urllib2
    try:
        from urllib.request import Request as _ab_Request, urlopen as _ab_urlopen
    except ImportError:
        try:
            from urllib2 import Request as _ab_Request, urlopen as _ab_urlopen
        except ImportError:
            _ab_Request = None

    def _ab_new_id():
        # MAS 的 python2 沙箱里没有 uuid 模块，逐级降级生成随机 id
        try:
            import uuid
            return uuid.uuid4().hex
        except Exception:
            pass
        try:
            import os
            return "".join(["%02x" % ord(c) for c in os.urandom(8)])
        except Exception:
            pass
        try:
            return "mas%016x" % renpy.random.getrandbits(64)
        except Exception:
            return "masdefault"

    # 默认配置，会被 config.json 覆盖
    MAS_AB_DEFAULT_CONFIG = {
        "bridge_url": "http://127.0.0.1:8765/api/mas/chat",
        "timeout": 150,
        "input_length": 200,
    }

    # 线程只改这个字典，主线程只读，避免碰 Ren'Py 的 API
    mas_ab_rt = {"busy": False, "result": None, "error": None}

    def mas_ab_clean(text):
        # Ren'Py 会把 [xxx] 当成插值字段、{xxx} 当成文本标签，
        # 所以显示前统一换成全角，避免 KeyError / 标签解析错误
        if text is None:
            return u""
        t = u"%s" % (text,)
        for pair in ((u"[", u"［"), (u"]", u"］"), (u"{", u"｛"), (u"}", u"｝")):
            t = t.replace(pair[0], pair[1])
        return t

    # ================= AI 情绪 → 莫妮卡表情 =================
    # 这版 MAS（0.12.15 汉化）的立绘代号 = 手臂编号(1-7) + 表情组。
    # 表情组只有 mod_assets/sprite_map.json 里那 18 个，别的拼法（1huat、3huau 之类）
    # 在这版里没有贴图，所以下面只用这 18 个真实存在的组合。
    mas_ab_valid_heads = (
        u"eua", u"eub", u"euc", u"eud", u"eka", u"ekc", u"ekd", u"esc", u"esd",
        u"hua", u"hub", u"hkb", u"lka", u"lkb", u"lkc", u"lkd", u"dsc", u"dsd",
    )

    mas_ab_emo_map = {
        # —— 平静 / 说话 ——
        u"neutral": u"1eua", u"normal": u"1eua", u"calm": u"1eua", u"idle": u"1eua",
        u"peaceful": u"1eua", u"平常": u"1eua", u"平静": u"1eua", u"温和": u"1eua",
        u"talk": u"1eud", u"speaking": u"1eud", u"说话": u"1eud", u"叙述": u"1eud",
        # —— 开心 ——
        u"happy": u"1hua", u"joy": u"1hua", u"joyful": u"1hua", u"smile": u"1hua",
        u"cheerful": u"1hua", u"glad": u"1hua",
        u"开心": u"1hua", u"高兴": u"1hua", u"愉快": u"1hua", u"微笑": u"1hua",
        u"laugh": u"1hub", u"laughing": u"1hub", u"giggle": u"1hub", u"lol": u"1hub",
        u"大笑": u"1hub", u"哈哈": u"1hub", u"笑": u"1hub",
        u"excited": u"1eub", u"thrilled": u"1eub", u"激动": u"1eub", u"兴奋": u"1eub",
        u"proud": u"1euc", u"pleased": u"1euc", u"smirk": u"1euc", u"得意": u"1euc", u"坏笑": u"1euc",
        # —— 喜欢 / 感动 ——
        u"love": u"1hkb", u"loved": u"1hkb", u"affection": u"1hkb", u"romantic": u"1hkb",
        u"adore": u"1hkb", u"affectionate": u"1hkb", u"moved": u"1hkb", u"touched": u"1hkb",
        u"喜欢": u"1hkb", u"爱": u"1hkb", u"心动": u"1hkb", u"感动": u"1hkb", u"温柔": u"1hkb",
        # —— 害羞 ——
        u"shy": u"1eka", u"embarrassed": u"1eka", u"bashful": u"1eka",
        u"害羞": u"1eka", u"不好意思": u"1eka", u"害臊": u"1eka",
        u"blush": u"1ekc", u"脸红": u"1ekc", u"害羞极了": u"1ekd", u"羞": u"1ekd",
        # —— 惊讶 / 害怕 ——
        u"surprised": u"1esc", u"surprise": u"1esc", u"shock": u"1esc", u"shocked": u"1esc",
        u"惊讶": u"1esc", u"吃惊": u"1esc", u"意外": u"1esc",
        u"scared": u"1esd", u"afraid": u"1esd", u"fear": u"1esd", u"worried": u"1esd",
        u"害怕": u"1esd", u"担心": u"1esd", u"惊恐": u"1esd",
        # —— 难过 / 哭 ——
        u"sad": u"1dsd", u"down": u"1dsd", u"disappointed": u"1dsd", u"lonely": u"1dsd",
        u"难过": u"1dsd", u"伤心": u"1dsd", u"失落": u"1dsd", u"孤单": u"1dsd",
        u"cry": u"1dsc", u"crying": u"1dsc", u"tears": u"1dsc", u"哭": u"1dsc", u"流泪": u"1dsc",
        # —— 委屈 / 生气 ——
        u"sad_smile": u"1lkb", u"bittersweet": u"1lkb", u"苦笑": u"1lkb", u"无奈": u"1lkb",
        u"upset": u"1lkc", u"sorry": u"1lkc", u"apologetic": u"1lkc",
        u"委屈": u"1lkc", u"抱歉": u"1lkc", u"内疚": u"1lkc",
        u"angry": u"1lkd", u"mad": u"1lkd", u"annoyed": u"1lkd", u"pout": u"1lkd",
        u"生气": u"1lkd", u"不满": u"1lkd", u"嘟嘴": u"1lkd", u"吃醋": u"1lka",
        # —— 思考 / 困 ——
        u"think": u"1euc", u"thinking": u"1euc", u"curious": u"1euc", u"wonder": u"1euc",
        u"思考": u"1euc", u"好奇": u"1euc", u"若有所思": u"1euc",
        u"sleepy": u"1dsd", u"tired": u"1dsd", u"exhausted": u"1dsd", u"bored": u"1dsd",
        u"困": u"1dsd", u"累": u"1dsd", u"想睡": u"1dsd", u"无聊": u"1dsd",
    }

    # 表情测试时把失败的代号记下来，方便告诉我哪几个不对
    mas_ab_emo_fail = []

    def mas_ab_emo_code(emo):
        if not emo:
            return None
        key = (u"%s" % (emo,)).strip().lower().replace(u"-", u"_").replace(u" ", u"_")
        if not key:
            return None
        # AI 直接给了代号（例如 hua / 4dsc），只要表情组是那 18 个之一就照用
        if key[0] in u"1234567" and key[1:4] in mas_ab_valid_heads:
            return key
        if key in mas_ab_valid_heads:
            return u"1" + key
        if key in mas_ab_emo_map:
            return mas_ab_emo_map[key]
        # 名字里带情绪词也能命中（AI 偶尔写成 "very_happy"、"有点害羞" 之类）
        for k in sorted(mas_ab_emo_map, key=lambda x: -len(x)):
            if k in key:
                return mas_ab_emo_map[k]
        # 认不出来的情绪：退回常态，至少不会让她僵在上一张脸上；
        # 顺便记下最后一条没认出的情绪，方便事后补表
        try:
            persistent.mas_ab_emo_unknown = key
        except Exception:
            pass
        return u"1eua"

    def mas_ab_show_code(code, record=False):
        # 用 MAS 自己的 mas_quipExp（本质是 renpy.show("monika "+代号)），
        # 不会打断她当前的位置/缩放；代号不存在时静默失败，绝不弹报错
        try:
            store.mas_quipExp(code)
            return True
        except Exception:
            pass
        try:
            renpy.show("monika " + code)
            return True
        except Exception:
            if record:
                mas_ab_emo_fail.append(code)
            return False

    def mas_ab_show_emo(emo, record=False):
        code = mas_ab_emo_code(emo)
        if not code:
            return False
        return mas_ab_show_code(code, record)

    def mas_ab_config():
        cfg = dict(MAS_AB_DEFAULT_CONFIG)

        saved = getattr(persistent, "mas_ab_config", None)
        if isinstance(saved, dict):
            cfg.update(saved)

        # 同目录的 config.json 优先级最高，方便改端口而不用进游戏
        try:
            with renpy.file("Submods/MonikaAstrBot/config.json") as f:
                ext = _ab_json.loads(f.read().decode("utf-8"))
            if isinstance(ext, dict):
                cfg.update(ext)
        except Exception:
            pass

        return cfg

    def mas_ab_ensure_session():
        sid = getattr(persistent, "mas_ab_session", None)
        if not sid:
            sid = _ab_new_id()
            persistent.mas_ab_session = sid
        return sid

    def mas_ab_reset_session():
        persistent.mas_ab_session = _ab_new_id()
        return persistent.mas_ab_session

    def mas_ab_worker(text, session_id, player_name, cfg):
        # 注意：配置和 persistent 都在主线程先读好再传进来，
        # 线程里不碰 renpy/persistent，避免跨线程访问出错
        rt = mas_ab_rt

        try:
            if _ab_Request is None:
                raise RuntimeError("当前环境没有 urllib.request")

            body = _ab_json.dumps({
                "session_id": session_id,
                "user_text": text,
                "player_name": player_name,
            }).encode("utf-8")

            # python2 的 urllib2.Request 不接受 method 参数：带 data 就是 POST
            req = _ab_Request(
                cfg["bridge_url"],
                data=body,
                headers={"Content-Type": "application/json"},
            )

            resp = _ab_urlopen(req, timeout=cfg["timeout"])
            try:
                raw = resp.read()
                if not isinstance(raw, str):
                    raw = raw.decode("utf-8")
                rt["result"] = _ab_json.loads(raw)
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
            rt["error"] = None

        except Exception as e:
            rt["result"] = None
            rt["error"] = "%s" % (e,)

        finally:
            rt["busy"] = False

    def mas_ab_start(text):
        rt = mas_ab_rt
        rt["busy"] = True
        rt["result"] = None
        rt["error"] = None

        sid = mas_ab_ensure_session()
        pname = getattr(persistent, "player", None) or "Player"
        cfg = mas_ab_config()

        if _ab_threading is None:
            # 没有 threading 就同步请求，会卡住画面一两秒但能出结果
            mas_ab_worker(text, sid, pname, cfg)
            return

        t = _ab_threading.Thread(target=mas_ab_worker, args=(text, sid, pname, cfg))
        t.daemon = True
        t.start()


init 5 python:
    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_ab_chat",
            category=["AI", "talk"],
            prompt="和莫妮卡聊聊天",
            pool=True,
            unlocked=True,
        )
    )

    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_ab_forget",
            category=["AI", "talk"],
            prompt="忘掉刚才聊的",
            pool=True,
            unlocked=True,
        )
    )

    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_ab_settings",
            category=["AI", "talk"],
            prompt="AI 聊天设置",
            pool=True,
            unlocked=True,
        )
    )

    addEvent(
        Event(
            persistent.event_database,
            eventlabel="mas_ab_emo_test",
            category=["AI", "talk"],
            prompt="表情测试（AI 用）",
            pool=True,
            unlocked=True,
        )
    )


label mas_ab_chat:
    $ _ab_cfg = mas_ab_config()
    m "想说什么都可以，我在听。"
    m "（直接按回车可以结束）"

label mas_ab_chat_input:
    $ _ab_cfg = mas_ab_config()
    $ _ab_text = renpy.input("对莫妮卡说：", length=_ab_cfg["input_length"], exclude="{}[]").strip()

    if not _ab_text:
        $ renpy.say(m, "好，那我们先不说了。")
        return

    if _ab_text in ("退出", "exit", "quit"):
        return

    $ mas_ab_start(_ab_text)

    while mas_ab_rt["busy"]:
        pause 0.1

    if mas_ab_rt["error"]:
        $ _ab_err = mas_ab_clean(mas_ab_rt["error"])
        $ renpy.say(m, "……等一下，我这边好像没接上。\n" + _ab_err)
        jump mas_ab_chat_input

    if not mas_ab_rt["result"]:
        $ renpy.say(m, "……我刚才走神了，你再说一遍好不好？")
        jump mas_ab_chat_input

    $ _ab_reply = mas_ab_rt["result"].get("text", "")

    if not _ab_reply:
        $ _ab_reply = "……我刚才走神了，你再说一遍好不好？"

    # AI 回包里带了情绪就让她换表情（<emotion:xx>，桥接已经抽出来了）
    if _ab_cfg.get("enable_emotion_sprite", True):
        $ mas_ab_show_emo(mas_ab_rt["result"].get("emotion"))

    # 用 renpy.say 而不是 m "[变量]"，避免回复里的方括号被当成插值
    $ renpy.say(m, mas_ab_clean(_ab_reply))

    # 装了 MonikaSweetTalk 的话，顺带判断这句是不是情话，是就加原生好感度
    if hasattr(store, "mas_st_apply_silent"):
        $ mas_st_apply_silent(_ab_text)

    jump mas_ab_chat_input


label mas_ab_forget:
    $ mas_ab_reset_session()
    $ renpy.say(m, "好啦，之前聊的那些我先装作不记得了。我们重新开始吧？")
    return


label mas_ab_settings:
    $ _ab_cfg = mas_ab_config()
    $ renpy.say(m, "我现在连的是这个地址：\n%s" % _ab_cfg["bridge_url"])

    menu:
        "换一个地址":
            $ _ab_new = renpy.input("新的桥接地址：", default=_ab_cfg["bridge_url"], length=200).strip()
            if _ab_new:
                $ persistent.mas_ab_config = {"bridge_url": _ab_new, "timeout": _ab_cfg["timeout"], "input_length": _ab_cfg["input_length"]}
                $ renpy.say(m, "记下了，下次就用这个。")
            else:
                $ renpy.say(m, "那就不改了。")
        "清空对话记忆":
            $ mas_ab_reset_session()
            $ renpy.say(m, "已经清空了。")
        "不改了":
            $ renpy.say(m, "好。")

    return


label mas_ab_emo_test:
    $ mas_ab_emo_fail = []
    python:
        _ab_pairs = []
        _ab_used = set()
        for _k in mas_ab_emo_map:
            _c = mas_ab_emo_map[_k]
            if _c not in _ab_used:
                _ab_used.add(_c)
                _ab_pairs.append((_k, _c))
        _ab_i = 0

    while _ab_i < len(_ab_pairs):
        $ _ab_k, _ab_c = _ab_pairs[_ab_i]
        $ _ab_ok = mas_ab_show_code(_ab_c, True)
        if _ab_ok:
            $ renpy.say(m, "「" + _ab_k + "」→ " + _ab_c)
        else:
            $ renpy.say(m, "「" + _ab_k + "」→ " + _ab_c + "（这个代号没有图）")
        $ _ab_i += 1

    if mas_ab_emo_fail:
        $ renpy.say(m, "这几个代号没找到图：" + "、".join(mas_ab_emo_fail))
    else:
        $ renpy.say(m, "全部代号都有立绘，表情系统没问题。")

    return
