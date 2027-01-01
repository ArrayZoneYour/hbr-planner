"""Make the familiar seat-first HTML from a validated replay."""

from .render import render
from .replay import NORMAL, PHASES

SCOPE = {
    "bench": "后排",
    "field": "场地",
    "front_others": "前排队友",
    "others": "其他队友",
    "none": "自动",
    "enemy": "敌方",
    "front": "我方前排",
    "all": "我方全体",
    "self": "自身",
}


def pct(points):
    return f"{points / 100:g}%"


def action(command, member, people):
    if isinstance(command, str):
        command = {"skill": command}
    key = command["skill"]
    skill = NORMAL if key == "normal" else member["skills"][key]
    target = people[command["target"]]["name"] if "target" in command else SCOPE[skill["target"]]
    return skill["kind"], skill["name"], target


def guide(plan, report, catalog=None):
    people = plan["members"]
    mode = "EX" if plan["mode"] == "ex" else "普通"
    demo = report["kind"] == "demo"
    team = []
    for m in people.values():
        style = catalog.style(m["style"])["style"] if catalog else m["style"]
        bar = "、".join(x["name"] for x in m["skills"].values()) or "普攻"
        passive = "、".join(
            catalog.skill(key)["name"] if catalog else key for key in m.get("passive", [])
        )
        kit = [bar, passive, m.get("kit"), "、".join(m.get("gear", []))]
        team.append(
            {
                "name": m["name"],
                "style": m.get("style_name", style),
                "style_id": m["style"],
                "kit": "　".join(v for v in kit if v),
            }
        )
    rows = []
    count = 0
    for r, s in zip(plan["rows"], report["history"], strict=True):
        if "open" in r:
            count = 0
        phase = PHASES[s["phase"]]
        if s["phase"] == "od":
            count += 1
            phase = f"OD{s['level']} · {count}"
        ids = r["seats"]
        decisions = []
        changes = []
        for slot, actor in enumerate(ids):
            name = people[actor]["name"]
            if actor in r["actions"]:
                details = action(r["actions"][actor], people[actor], people)
                decisions.append([name, slot, *details])
                changes.append(f"{name} {s['before'][actor]}→{s['after'][actor]}")
        notes = []
        if "open" in r:
            notes.append(f"先开 OD{r['open']}（开前 {pct(s['od_charged'])}）")
        if r.get("follow"):
            notes.append(r["follow"]["reason"])
        if r.get("note"):
            notes.append(r["note"])
        if s["enemy"]:
            notes.append("敌方行动 · " + s["enemy"])
        notes.extend(
            [
                "SP  " + "，".join(changes),
                f"OD  {pct(s['od_ready'])} → {pct(s['od_end'])}，剩 {s['stock']} 格额度",
            ]
        )
        if "ep_before" in s:
            notes.append(
                "EP  "
                + "，".join(
                    f"{people[a]['name']} {start}→{s['ep_after'][a]}"
                    for a, start in s["ep_before"].items()
                )
            )
        if s["sync"] is not None:
            notes.append(f"同步 {s['sync']}%")
        if s["exceed"] is not None:
            notes.append(f"超越 {s['exceed']}%")
        rows.append(
            dict(
                id=f"step-{s['index']}",
                turn=f"T{s['turn']}",
                phase=phase,
                formation=[people[a]["name"] for a in ids],
                actions=decisions,
                note="。".join(notes),
            )
        )
    score = []
    if "threshold" in report["score"]:
        t = report["score"]["threshold"]
        score.append(
            (f"目标 {t['target']:,} 分", f"要求最高单动伤害至少 {t['damage']:,}，仍需实际完成战斗。")
        )
    if "conditional" in report["score"]:
        t = report["score"]["conditional"]
        score.append(("条件估分", f"假如单动能打出 {t['damage']:,}，估分 {t['score']:,}。"))
    score.extend(
        [("采用的假设", " ".join(plan["assumptions"])), ("核对范围", " ".join(report["warnings"]))]
    )
    return dict(
        event="演示" if demo else str(plan["edition"]),
        title=plan["title"],
        rule=mode + " · " + ("不加挑战" if plan["rule"] == "none" else "挑战 " + plan["rule"]),
        summary=f"共 {len(rows)} 动",
        deadline="虚构演练 · 不可照搬" if demo else plan["at"],
        team=plan.get("squad") or plan.get("exceed") or "行动总览",
        opening=plan.get("setup", "前排在左，后排在右。"),
        status="合成示例" if demo else "资源推演 · 未实测",
        cue="点回合查看选招时的 SP、OD 和敌方行动。",
        setup="核对风格和装备后再进场。",
        score=score,
        members=team,
        stages=[dict(title="按选招顺序", lead="一次追加或 OD 行动单列一行", rows=rows)],
    )


def page(plan, report, catalog=None, *, credit=""):
    return render(guide(plan, report, catalog), catalog, credit=credit)
