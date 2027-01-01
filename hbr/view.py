"""Make the familiar seat-first HTML from a validated replay."""

from collections import Counter

from .panel import SIX, TYPES, charm_slot, item_slot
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


STAT_NAMES = dict(
    str="力", dex="巧", con="体", spr="精", wis="智", luk="运",
    dp="DP", hp="HP", sp="SP", critical_rate="暴击率",
)


def item_view(catalog, item, entry, count, spec=None):
    """Keep base rolls and equipped +slots separate, even for identically named items."""
    slot = item_slot(item)
    group, field = {
        "booster": ("seraphbooster", "boostername"),
        "chip": ("seraphsphere", "spherename"),
    }.get(slot, ("accessory", "name"))
    name = catalog.zh.get(group, {}).get(field, {}).get(item["label"])
    if not name:
        legacy = slot if slot in ("booster", "chip") else "accessory"
        name = catalog.zh.get(legacy, {}).get("name", {}).get(item["label"]) or item["name"]
    amount = entry.partition("@")[2]
    spec = spec or {}
    if spec.get("soul_level"):
        name += f' Lv.{spec["soul_level"]}'
    if slot == "charm":
        attr = charm_slot(item, amount or None).split(":")[1]
        if not amount and item.get("effects"):
            amount = str(item["effects"][0]["value"][0])
        return slot, dict(name=name, stat=STAT_NAMES[attr], amount=amount, attribute=attr)

    base = []
    if slot in ("ring", "earring", "bracelet", "necklace", "orb"):
        chosen = list(item.get("effects", []))
        for i, roll in enumerate(spec.get("rolls", [])):
            chosen.append(item["rng_eff"][i][roll])
        for effect in chosen:
            attr = TYPES.get(effect["type"])
            numeric = effect.get("value_type") in ("RealNumber", "Addition")
            if attr and numeric and not effect.get("condition"):
                prefix = "+" if attr == "sp" else ""
                base.append(f'{STAT_NAMES[attr]}{prefix}{effect["value"][0]}')
    options = Counter()
    for gem in spec.get("gems", []):
        options[gem["stat"]] += gem["value"]
    extra = [
        f'{STAT_NAMES[k]}+{format(v, ".15g")}{"%" if k == "critical_rate" else ""}'
        for k, v in options.items()
    ]
    return slot, dict(name=name, count=count, base=base, extra=extra)


def equipment_view(catalog, gear, entries, *, samples=None):
    """The generic ledger identifies item types. Only EX selects inventory instances."""
    result = {}
    for key, count in Counter(entries).items():
        if catalog is None:
            # Synthetic plans have no game catalog. Keep ledger identifiers off the roster.
            slot, name = {"SpPendant": ("necklace", "回能项链")}.get(key, ("other", "演示装备"))
            row = dict(name=name, count=count, base=[], extra=[])
        else:
            if samples is None:
                entry, spec = key, None
            else:
                saved, spec = samples[key]
                entry = saved["item_id"]
            item = gear[entry.partition("@")[0]]
            slot, row = item_view(catalog, item, entry, count, spec)
        result.setdefault(slot, []).append(row)
    if "charm" in result:
        result["charm"].sort(key=lambda x: SIX.index(x["attribute"]))
    return result


def guide(plan, report, catalog=None, *, armory=None):
    people = plan["members"]
    mode = "EX" if plan["mode"] == "ex" else "普通"
    demo = report["kind"] == "demo"
    team = []
    gear = catalog.gear() if catalog and armory is None else None
    selections = Counter(
        (actor, move if isinstance(move, str) else move["skill"])
        for row in plan["rows"]
        for actor, move in row["actions"].items()
    )
    for actor, m in people.items():
        style = catalog.style(m["style"])["style"] if catalog else m["style"]
        spells = {}
        for key, sk in m["skills"].items():
            cost = "全部" if sk["cost"] == "all" else str(sk["cost"])
            spells[key] = dict(
                name=sk["name"], kind=sk["kind"], price=sk.get("resource", "sp").upper() + " " + cost
            )
            n = selections[actor, key]
            spells[key]["selections"] = n
            if n and "uses" in sk:
                # A generic proposal does not establish free casts or automatic repeats.
                spells[key]["usage"] = f"选 {n} 次"
        passive = {
            k: dict(name=catalog.skill(k)["name"] if catalog else k) for k in m.get("passive", [])
        }
        team.append(
            dict(
                name=m["name"],
                style=m.get("style_name", style),
                style_id=m["style"],
                skills=spells,
                passives=passive,
                note=m.get("kit", ""),
                gear=equipment_view(catalog, gear, m.get("gear", [])) if armory is None else {},
                stats={k.upper(): m[k] for k in ("dp", "sp", "ep") if k in m},
            )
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
