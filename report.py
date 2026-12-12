"""Self-contained, offline report. No web requests or executable log text."""
from html import escape

EFFECT = {"rotation": "旋转跟随", "ads": "开镜拉入", "slowdown": "准星减速"}
KIND = {"pilot": "铁驭", "npc": "NPC", "titan": "泰坦"}
ZOOM = {"zoom": "稳定开镜", "hip": "腰射", "transition": "开镜过渡"}
CONTROL = {"rotation": "水平角速度 °/s", "slowdown": "右杆 X", "ads": "起始偏角 °"}
PHASE = {"off": "关闭组", "stock": "原版组", "test": "待测组"}
NOTES = {
    "speed_only": "已测得扫过目标时的转速。计算减速比例还需要同条件关闭组。",
    "mixed": "示例与实测日志不能一起分析。请移除示例后重试。",
    "player": "当前并非可测的本地铁驭", "weapon": "没有有效装备", "target": "视野中心附近没有可测对象",
    "crowd": "有多个可见对象", "occluded": "视线受阻", "state": "游戏状态不符",
    "error": "脚本采样异常，请检查日志中的 Sample error", "controller": "游戏未处于手柄模式，采样已中断",
    "fire": "按下开火键", "offset": "准星偏离过大或俯仰过陡", "stick": "减速实验需要稳定横推右杆",
    "manual": "右杆有明显输入", "zoom": "开镜状态不稳定", "timing": "时间不连续",
    "motion": "横向位移不足、转向或垂直运动过大", "moving": "参考对象方向发生变化",
    "center": "开镜初始偏角太小", "unstable": "摇杆幅度或垂直视角不稳", "jump": "时间过短或视角跳变",
    "bad_record": "记录损坏或缺行，整段已排除", "incomplete": "录制未结束，整段已排除",
    "missing": "没有完整记录。请确认记录器已加载，进入多人对局用手柄操作至少 10 秒，再导入本次测量日志。",
    "short": "这份记录无法提供稳定估计。请检查是否有持续的手柄交战数据。",
    "need_test": "分项测量每组至少需要 3 个合格窗口。", "need_off": "缺少 3 个合格 off 窗口。",
    "need_stock": "缺少 3 个合格 stock 窗口。", "mismatch_off": "关闭组距离或输入条件不匹配。",
    "mismatch_stock": "原版组距离或输入条件不匹配。", "outside": "原始值超出 0–1，检查手动输入及场景差异。",
    "uncalibrated": "尚未扣除关闭组，仅表示表观响应。", "spread": "窗口之间波动较大，建议重复实验。",
    "weak": "参照信号太弱、反向或不稳定，无法可靠校准。", "relative_outside": "相对值超界，可能由噪声、条件差异或超过原版引起。"
}

STYLE = """
:root{color-scheme:dark;--ink:#ecf3fa;--dim:#a1b1c4;--edge:#2b4051;--mint:#70ebcb}
*{box-sizing:border-box}body{margin:0;background:#0a111b;color:var(--ink);font:15px/1.65 system-ui,'Microsoft YaHei',sans-serif}
main{max-width:1100px;margin:auto;padding:46px 28px}h1,h2,h3,p{margin:0}h1{font-size:clamp(30px,5vw,47px);letter-spacing:-1px}
h2{font-size:23px}small,.meta,p{color:var(--dim)}.brand{letter-spacing:.15em;color:var(--mint);font:700 13px monospace}
.bar,.row,.links{display:flex;align-items:center;justify-content:space-between;gap:13px;flex-wrap:wrap}
.bar{padding:24px 0;border-bottom:1px solid var(--edge);margin-bottom:26px}.links{justify-content:flex-start}
a{color:var(--mint);text-decoration:none;border-bottom:1px solid #30625d}article,aside{margin:16px 0 24px;background:#101d2b;border:1px solid var(--edge);border-radius:14px;padding:24px}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:24px;margin:24px 0}
.big{font:600 clamp(24px,4vw,40px)/1.45 Consolas,monospace;font-variant-numeric:tabular-nums}
.track{height:5px;background:#25384b;margin:8px 0 10px;border-radius:5px}.fill{height:100%;border-radius:5px}
.scroll{overflow:auto}table{border-collapse:collapse;text-align:right;width:100%;font-variant-numeric:tabular-nums}
th,td{white-space:nowrap;border-bottom:1px solid var(--edge);padding:10px 8px}th{color:var(--dim);font-size:13px;font-weight:500}
td:first-child,th:first-child{text-align:left}.warn{color:#ffd399;margin-top:12px}aside{background:#132131}summary{cursor:pointer}
ul{padding-left:19px;margin:8px 0}li{margin:6px 0}footer{margin-top:26px;padding:16px 0;border-top:1px solid var(--edge);color:var(--dim)}
@media(max-width:650px){.metrics{grid-template-columns:1fr;gap:8px}main{padding:26px 13px}article,aside{padding:16px}}
"""


def fmt(n):
    return "—" if n is None else f"{n:.3f}"


def metric(name, value, detail, color, scale=1):
    width = 0 if value is None else 100*value/scale
    return (f'<div><span>{name}</span><div class="big" style="color:{color}">{fmt(value)}</div>'
            f'<div class="track"><div class="fill" style="width:{width:.3f}%;background:{color}"></div></div>'
            f'<small>{detail}</small></div>')


def panel(g):
    e = g["effect"]
    label = "自动记录" if g["group"] == "auto" else "组 " + g["group"]
    title = f'{KIND[g["kind"]]} · {ZOOM[g["zoom"]]} · {escape(g["gun"])}'
    if g["direction"]:
        title += " · " + g["direction"]
    auto = g["group"] == "auto"
    s = [f'<article><div class="row"><h2>{EFFECT[e]} / {label}</h2><div class="meta">{title}</div></div>',
         '<div class="metrics">']
    if auto and e == "slowdown":
        speed = fmt(g["phases"]["test"]["median"]) if g["phases"]["test"]["n"] >= 3 else "—"
        s.append(f'<div>扫过目标的转速<div class="big">{speed} °/s</div><small>需要关闭组才能换算减速比例</small></div>')
    else:
        s.append(metric("观测系数 · 0–1", g["score"], "未裁剪 " + fmt(g["raw"]), "#70ebcb"))
    if not auto:
        s.append(metric("相对原版 · 0–1", g["relative"], "未裁剪 " + fmt(g["relative_raw"]), "#88baff"))
        s.append(metric("约定换算 · 0–0.6", g["nominal"], "原版按 0.6 计，仅供对照", "#cab1ff", .6))
    s.extend([
         '</div><div class="scroll"><table><thead><tr><th>采集组</th><th>窗口</th>',
         '<th>响应中位数'+(' °/s' if e == "slowdown" else '')+'</th><th>中位绝对偏差</th>',
         '<th>距离</th><th>'+CONTROL[e]+'</th></tr></thead><tbody>'])
    for phase, label in ({"test": "本次观测"} if auto else PHASE).items():
        p = g["phases"].get(phase)
        if p:
            s.append(f'<tr><td>{label}</td><td>{p["n"]}</td><td>{fmt(p["median"])}</td>'
                     f'<td>{fmt(p["mad"])}</td><td>{p["distance"]:.1f}</td><td>{fmt(p["control"])}</td></tr>')
        else:
            s.append(f'<tr><td>{label}</td><td>0</td><td colspan="4">无有效窗口</td></tr>')
    s.append("</tbody></table></div>")
    if g["notes"]:
        s.append('<div class="warn">'+" ".join(NOTES[n] for n in g["notes"])+"</div>")
    return "".join(s)+"</article>"


def headline(summary):
    e = summary.get("estimate")
    rate = summary.get("sample_hz")
    hz = f"连续采样 {rate:.1f} Hz" if rate else "采样频率待测"
    heading = f'<article><div class="row"><h2>实测旋转跟随系数</h2><small>{hz}</small></div>'
    if not e:
        return heading + '<div class="big">—</div><p>本次无法稳定区分手动转向与目标跟随。请查看下方样本诊断。没有结果不代表强度为零。</p></article>'
    title = f'{KIND[e["kind"]]} · {ZOOM[e["zoom"]]} · {escape(e["gun"])}'
    if e.get("method") == "match":
        return (heading + f'<div class="big" style="color:var(--mint)">{fmt(e["value"])}</div>'
                f'<p>实战估算 · {title} · {e["chunks"]} 个片段 · {e["n"]} 个短窗口，其中 {e["firing"]} 个有开火输入</p>'
                f'<p>分批复算 {fmt(e["low"])} 至 {fmt(e["high"])} · 未裁剪 {fmt(e["raw"])}</p>'
                '<p>已考虑右杆输入和开火状态。显示通过检查且窗口最多的一组。动作延迟、后坐力和主动跟枪仍可能影响结果。分批复算范围仅描述稳定性。</p></article>')
    group = "自然松杆片段" if e["group"] == "auto" else "手动组 " + e["group"]
    method = "两向中位数等权" if e["balanced"] else "合并中位数，建议补足双向移动"
    baseline = "已扣除关闭组" if e["offset"] is not None else "未扣除关闭组"
    note = ""
    if e["q75"]-e["q25"] > .2 or not 0 <= e["raw"] <= 1:
        note = '<p class="warn">波动较大或超出显示范围，请核对未裁剪值并重复测量。</p>'
    return (heading + f'<div class="big" style="color:var(--mint)">{fmt(e["value"])}</div>'
            f'<p>{group} · {title} · {e["n"]} 个窗口 · 负向 / 正向 {e["sides"][0]} / {e["sides"][1]}</p>'
            f'<p>中间 50% 的窗口 {fmt(e["q25"])} 至 {fmt(e["q75"])} · 未裁剪 {fmt(e["raw"])} · {method} · {baseline}</p>'
            '<p>按目标与视角的实际水平角度变化估算。这个数描述本次跟随表现，不能直接读出内部设置。下方分组使用合并中位数，双向样本不均时可能与此数不同。</p>'
            + note + '</article>')


def match_table(groups):
    reasons = {"short":"同组样本少", "coupled":"目标运动不足或与操作难以分开", "unstable":"分批结果不稳或噪声过大"}
    rows = []
    for g in groups:
        label = f'{KIND[g["kind"]]} · {ZOOM[g["zoom"]]} · {escape(g["gun"])}'
        status = reasons.get(g["reason"], fmt(g["value"]))
        rows.append(f'<tr><td>{label}</td><td>{g["chunks"]}</td><td>{g["n"]}</td><td>{g["firing"]}</td><td>{status}</td></tr>')
    return ('<aside><div class="row"><h3>实战样本诊断</h3><a href="match.csv">导出短窗口</a></div>'
            '<div class="scroll"><table><thead><tr><th>条件</th><th>片段</th><th>短窗口</th><th>含开火</th><th>跟随估计</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table></div><p>每组至少 24 个短窗口，来自至少 5 个记录片段。控制输入后仍需有可区分的目标运动。实战估算不足时，优先查看自然松杆片段。</p></aside>')


def render(summary):
    s = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>AA Meter · 手柄辅瞄测量</title><style>'+STYLE+'</style><main>',
         '<div class="brand">AA METER / TITANFALL 2</div><h1>手柄辅瞄测量</h1>',
         '<p>观测系数表示这组场景中视角的实际响应。各项分母不同，请分别阅读。缺少证据时显示 —。</p>',
         f'<div class="bar"><b>{summary["sessions"]} 个记录片段　 {summary["frames"]} 条手柄采样　 {summary["match_count"]} 个实战短窗口　 {summary["valid_windows"]} 个分项窗口</b>',
         '<div class="links"><a href="frames.csv">采样数据</a><a href="windows.csv">窗口数据</a><a href="summary.json">JSON</a></div></div>']
    s.append(headline(summary))
    if summary["match_groups"]:
        s.append(match_table(summary["match_groups"]))
    if summary["demo"]:
        s.insert(3, '<aside class="warn"><b>合成示例</b>　这些数字来自已知输入，只用于检验算法。请单独导入游戏日志进行实测。</aside>')
    if summary.get("auto_chunks"):
        s.append('<aside><h3>自动记录 · 手柄</h3><p>下面仅列分项分析，另用严格条件筛选。分项空缺不影响上方实战估算。旋转跟随和开镜拉入显示观测值，准星减速可查看转速。没有单独录制的对照时，不推算相对原版倍率。自动片段与手动实验分开统计。</p></aside>')
    for k, n in summary["warnings"].items():
        s.append(f'<p class="warn">{NOTES[k]} × {n}</p>')
    for g in sorted(summary["groups"], key=lambda g: (g["group"], ["rotation", "slowdown", "ads"].index(g["effect"]))):
        s.append(panel(g))
    if summary["rejected"]:
        s.append('<aside><h3>未采用的记录 · 分项分析</h3><p>这些限制仅适用于分项分析。实战估算可采用开火及主动推杆时的记录。计数按各项检查触发的次数统计，包含单帧、断点和窗口。</p>')
        for reason, count in summary["rejected"].items():
            s.append(f'<div class="row"><span>{NOTES[reason]}</span><b>{count}</b></div>')
        s.append('</aside>')
    s.append("""<aside><h3>怎样读数</h3><ul>
<li>分项旋转跟随测量松开右杆时，视角随对象水平角度变化的比例。开镜拉入测量初始角差被消除的比例。</li>
<li>减速比较相似推杆输入下的转向速度。关闭组缺失时无法确定减速量。</li>
<li>相对原版以同条件关闭组为 0、原版组为 1。约定换算等于该值乘以 0.6，无法用来证明游戏内部常数。</li>
<li>0 和 1 是显示边界。请结合未裁剪值、样本数量和离散程度判断是否需要重测。相同录制内多个窗口可能相关。</li>
</ul></aside><footer>AA Meter 1.3.0 · 仅在本地分析 · 测试分组由录制者指定，程序无法验证游戏内的真实开关。</footer></main></html>""")
    return "".join(s)
