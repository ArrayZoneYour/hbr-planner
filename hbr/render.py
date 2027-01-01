"""Render a single offline rotation using the six-seat or six-character action grid."""

from html import escape
from pathlib import Path

from .files import text
from .portraits import portrait

HERE = Path(__file__).resolve().parent
POSITIONS = ("前左", "前中", "前右", "后左", "后中", "后右")
KINDS = ("support", "weak", "attack", "finish", "ordinary")


def model_credit(model, version):
    """Only label the planner when explicitly supplied by the caller."""
    if model is None:
        if version is not None:
            raise ValueError("请同时填写 --model 和 --model-version")
        return ""
    name = text(model, "模型名称", 48).strip()
    release = text(version, "模型版本", 48).strip() if version is not None else "版本未确认"
    return f"{name} · {release}"


def action_cell(name, index, action, seat, position_label, icon):
    attrs = f'data-member="{index}" data-person="{escape(name)}"'
    if not action and seat is None:
        return f'<td {attrs} class="bench"><span aria-hidden="true">—</span><span class="sr">本动无指令</span></td>'
    label = position_label or POSITIONS[seat]
    full_label = label
    if label in POSITIONS:
        rank = "front" if seat < 3 else "back"
        full_label = ("前排" if seat < 3 else "后排") + " · " + label[-1]
        attrs += f' data-seat="{seat}" data-rank="{rank}" style="--col:{seat % 3 + 2};--band:{seat // 3 + 1}"'
    elif label in ("前排", "后排"):
        rank = "front" if label == "前排" else "back"
        attrs += f' data-rank="{rank}"'
    attrs += f' data-position="{escape(label)}"'
    identity = (
        f'<div class="cell-who"><span class="seat-tag">{escape(full_label)}</span>'
        f'<span class="actor">{icon if action else ""}{escape(name)}</span></div>'
    )
    if not action:
        return f'<td {attrs} class="bench">{identity}<span class="idle">无指令</span></td>'
    _, _, kind, skill, target = action
    if kind not in KINDS:
        raise ValueError(f"Invalid skill type for {name}")
    return (
        f'<td class="skill {kind}" {attrs}>{identity}<strong>{escape(skill)}</strong>'
        f'<span class="target">{escape(target)}</span></td>'
    )


def table_head(character_header, by_seat):
    turn = '<th scope="col" class="first">回合<small>点回合看提示</small></th>'
    characters = f'<tr class="character-cols">{turn}{character_header}</tr>'
    if not by_seat:
        return characters
    ranks = '<th scope="colgroup" colspan="3" class="front-group">前排</th><th scope="colgroup" colspan="3" class="back-group">后排</th>'
    lanes = "".join(
        f'<th scope="col" class="{rank}-lane"><span class="sr">{side}排</span>{lane}</th>'
        for rank, side in [("front", "前"), ("back", "后")]
        for lane in "左中右"
    )
    return (
        '<tr class="seat-groups"><th class="first" rowspan="2" scope="col">回合<small>点回合看提示</small></th>'
        f'{ranks}</tr><tr class="seat-lanes">{lanes}</tr>{characters}'
    )


# Fixed slot glyphs and headings. No user-provided IDs become CSS or SVG.
KIT_ROWS = {
    "support": ("支援", "M9 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8M2 20a7 6 0 0 1 14 0m3-13v6m-3-3h6"),
    "skills": ("主动技能", "M11 2 4 14h7l-1 8 10-13h-8l2-7Z"),
    "passives": ("被动技能", "M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM8 11l3 3 5-5"),
    "booster": ("增幅器", "M12 2 3 7v10l9 5 9-5V7ZM7 13l5-5 5 5m-8 3 3-3 3 3"),
    "chip": ("芯片", "M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6 0V2M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3"),
    "ring": ("戒指", "M8 9a7 7 0 1 0 8 0M7 5l2-2h6l2 2-5 6ZM7 5h10"),
    "earring": ("耳环", "M7 6a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm0 0v4l-4 6 4 5 4-5-4-6M17 6a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm0 0v4l-4 6 4 5 4-5-4-6"),
    "bracelet": ("手环", "M2 10a10 6 0 1 0 20 0 10 6 0 1 0-20 0ZM2 10v4a10 6 0 0 0 20 0v-4M9 16v3m6-3v3"),
    "necklace": ("项链", "M3 3q1 12 9 12t9-12M12 14l-3 4 3 4 3-4Z"),
    "soul": ("专属魂", "M12 2C11 9 4 9 5 16a7.2 7.2 0 0 0 14-2q0-4-3-7l-1 4ZM12 13q-6 8 0 9 6-1 0-9Z"),
    "orb": ("宝玉", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM7 12q0-5 5-5"),
    "charm": ("吊饰", "M12 2 5 11l7 8 7-8ZM5 11h14m-7-9v17m-3-2-1 4m7-4 1 4"),
    "other": ("装备", "M3 5h18v14H3ZM8 5V3h8v2M3 11h18m-9-2v4"),
    "stats": ("入场参考", "M3 21h18M5 17v-5m7 5V4m7 13V8"),
    "note": ("补充", "M5 3h14v18H5ZM9 8h6m-6 4h6m-6 4h4"),
}


def kit_label(key):
    label, path = KIT_ROWS[key]
    return (
        f'<span class="slot-label"><svg viewBox="0 0 24 24" aria-hidden="true">'
        f'<path d="{path}"/></svg>{label}</span>'
    )


def source_hint(spell):
    text = spell.get("source")
    return f'<span class="origin">{escape(text)}</span>' if text else ""


def spell_list(member):
    rows = []
    for sk in member["skills"].values():
        kind = sk["kind"] if sk["kind"] in KINDS else "ordinary"
        hints = []
        if sk.get("usage"):
            hints.append(escape(sk["usage"]))
        if "estimate_level" in sk:
            hints.append(f'估算 Lv.{escape(str(sk["estimate_level"]))}')
        notes = "".join(f"<small>{hint}</small>" for hint in hints)
        rows.append(
            f'<div class="spell {kind}"><span>{escape(sk["name"])}{notes}{source_hint(sk)}</span>'
            f'<em>{escape(sk["price"])}</em></div>'
        )
    return "".join(rows) or '<span class="no-item">普攻</span>'


def gear_slot(key, items):
    if key == "charm":
        return '<div class="charms">' + "".join(
            f'<span title="{escape(x["name"])}"><i>{escape(x["stat"])}</i>'
            f'<span>{escape(x["name"])}</span><b>{("+" + escape(x["amount"])) if x["amount"] else "?"}</b></span>'
            for x in items
        ) + "</div>"
    cells = []
    for item in items:
        count = f'<em>×{item["count"]}</em>' if key == "chip" or item["count"] > 1 else ""
        lines = []
        for field, label in (("base", "基础"), ("extra", "附加")):
            if item[field]:
                values = "".join(f"<span>{escape(v)}</span>" for v in item[field])
                lines.append(f'<span class="roll {field}"><i>{label}</i>{values}</span>')
        cells.append(f'<div class="piece"><b>{escape(item["name"])}{count}</b>{"".join(lines)}</div>')
    return "".join(cells)


def kit_fields(m, photo):
    info = {}
    if s := m.get("support"):
        info["support"] = (
            f'<div class="partner">{photo}<div><b>{escape(s["name"])}</b>'
            f'<em>{escape(str(s["lb"]))} 突</em><small>{escape(s["style"])}</small></div></div>'
        )
    elif photo:
        info["support"] = photo
    info["skills"] = spell_list(m)
    if m["passives"]:
        info["passives"] = "".join(
            f'<span class="passive">{escape(p["name"])}{source_hint(p)}</span>'
            for p in m["passives"].values()
        )
    for key, items in m["gear"].items():
        info[key] = gear_slot(key, items)
    info["stats"] = "".join(
        f'<span>{escape(k)} <b>{escape(str(v))}</b></span>' for k, v in m["stats"].items()
    )
    if m["note"]:
        info["note"] = escape(m["note"])
    return info


def loadout(members, icons, icon, start):
    order = {m["name"]: m for m in members}
    lineup = [order[name] for name in start] if start else members
    fields = [
        kit_fields(m, icon(m, "support_id", m.get("support_label", "支援"))) for m in lineup
    ]
    keys = [k for k in KIT_ROWS if any(k in data for data in fields)]
    labels = "".join(
        f'<div class="slot-title" style="grid-row:{i}">{kit_label(key)}</div>'
        for i, key in enumerate(keys, 2)
    )
    title = "开场站位" if start else "主战"
    result = [
        '<div class="kit"><div class="slot-index" aria-hidden="true">'
        f'<div class="kit-corner">{title}</div>{labels}</div>'
    ]
    for idx, (m, data) in enumerate(zip(lineup, fields, strict=True)):
        name = escape(m["name"])
        style = escape(m.get("main_style", m["style"]))
        pos = POSITIONS[idx] if start else str(idx + 1)
        lb = f'<em>{escape(str(m["lb"]))} 突</em>' if "lb" in m else ""
        capacity = ""
        if "capacity" in m:
            used = len(m["skills"]) + len(m["passives"])
            capacity = f'<span class="capacity">技能格 {used}/{escape(str(m["capacity"]))}</span>'
        group = "vanguard" if idx < 3 else "rear"
        result.append(
            f'<div class="combatant {group}" style="--who:{idx + 2}">'
            f'<button type="button" class="pick" aria-pressed="false">'
            f'<span class="place">{pos}</span><span class="identity">{icons[m["name"]]}'
            f'<span><b>{name}</b>{lb}<small>{style}</small></span></span></button>'
            f'<div class="loadout"><div class="moveset">'
            f'<div class="load-name"><b>{name}</b>{lb}<span>{style}</span>{capacity}</div>'
        )
        for side in (True, False):
            if not side:
                result.append('</div><div class="equipment">')
            for i, key in enumerate(keys, 2):
                if (key in ("support", "skills", "passives", "stats", "note")) != side:
                    continue
                cell = data.get(key, '<span class="no-item" aria-label="未指定">—</span>')
                result.append(
                    f'<div class="kit-row slot-{key}" style="--line:{i}" role="group" '
                    f'aria-label="{KIT_ROWS[key][0]}">{kit_label(key)}'
                    f'<div class="slot-data">{cell}</div></div>'
                )
        result.append("</div></div></div>")
    return "".join(result) + "</div>"


def render(guide, catalog=None, *, credit=""):
    members = guide["members"]
    names = [m["name"] for m in members]
    if len(set(names)) != 6 or len(names) != 6:
        raise ValueError("The axis requires six distinct characters")

    def icon(member, key, title):
        if catalog is None or key not in member:
            return ""
        return portrait(catalog.styles.get(member[key], {}), title)

    icons = {m["name"]: icon(m, "style_id", m["style"]) for m in members}
    header = "".join(
        f'<th scope="col"><div class="who">{icons[m["name"]]}<div><b>{escape(m["name"])}</b>'
        f"<small>{escape(m['style'])}</small></div></div></th>"
        for m in members
    )
    by_seat = any("formation" in row for stage in guide["stages"] for row in stage["rows"])
    formation = None
    mode = "seat-mode" if by_seat else "character-mode"
    switch = (
        '<div class="axis-mode" role="group" aria-label="行动排列方式" hidden>'
        '<button type="button" data-order="seat" aria-pressed="true">按站位</button>'
        '<button type="button" data-order="character" aria-pressed="false">按角色</button></div>'
        if by_seat
        else ""
    )
    views = {"axis": "行动总览", "roster": "配队与技能", "score": "分数线"}
    rows = []
    anchors = set(views) | {f"show-{key}" for key in views}
    for stage in guide["stages"]:
        rows.append(
            f'<tbody><tr class="stage"><th colspan="7"><b>{escape(stage["title"])}</b>'
            f"<span>{escape(stage['lead'])}</span></th></tr></tbody>"
        )
        for row in stage["rows"]:
            anchor = row["id"]
            if (
                not anchor.isascii()
                or not anchor.replace("-", "").isalnum()
                or anchor in anchors
                or anchor.startswith("tip-")
            ):
                raise ValueError(f"Invalid or repeated turn id {anchor}")
            anchors.add(anchor)
            actions = {a[0]: a for a in row["actions"]}
            seats = {a[1] for a in row["actions"]}
            if (
                len(actions) != len(row["actions"])
                or len(actions) != len(seats)
                or not actions.keys() <= set(names)
            ):
                raise ValueError(f"Invalid lineup at {anchor}")
            if not seats or not all(type(seat) is int and 0 <= seat < 6 for seat in seats):
                raise ValueError(f"Invalid positions at {anchor}")
            if "formation" in row:
                formation = row["formation"]
                if len(formation) != 6 or set(formation) != set(names):
                    raise ValueError(f"Formation must assign all six characters at {anchor}")
            if by_seat and (
                not formation
                or row.get("position_labels")
                or any(formation[a[1]] != a[0] for a in actions.values())
            ):
                raise ValueError(f"Actions disagree with the formation at {anchor}")
            has_front = any(seat < 3 for seat in seats)
            has_back = any(seat >= 3 for seat in seats)
            extra_class = " has-back-only" if has_back and not has_front else ""
            rows.append(
                f'<tbody id="{anchor}"><tr class="action{extra_class}" style="--bands:{1 + int(has_back and has_front)};--actor-bands:{(len(actions) + 2) // 3}">'
                f'<th class="rhead" scope="row"><button class="turn" type="button" aria-controls="tip-{anchor}" '
                f'aria-expanded="false"><b>{escape(row["turn"])}</b><span class="phase">{escape(row["phase"])}</span>'
                '<i aria-hidden="true">⌄</i></button></th>'
            )
            for slot, name in enumerate(formation if by_seat else names):
                action = actions.get(name)
                seat = action[1] if action else None
                if by_seat:
                    seat = slot
                place = row.get("position_labels", {}).get(name)
                rows.append(action_cell(name, names.index(name), action, seat, place, icons[name]))
            note = escape(row["note"])
            rows.append(
                f'</tr><tr id="tip-{anchor}" class="noterow" hidden><td colspan="7"><p>{note}</p></td></tr></tbody>'
            )
    columns = (
        '<colgroup span="1"></colgroup><colgroup span="3"></colgroup><colgroup span="3"></colgroup>'
        if by_seat
        else ""
    )
    score = "".join(
        f"<h3>{escape(title)}</h3><p>{escape(detail)}</p>" for title, detail in guide["score"]
    )
    first = next((row for stage in guide["stages"] for row in stage["rows"]), {})
    roster = loadout(members, icons, icon, first.get("formation"))
    # Use native controls even where a preview swallows links or suppresses scripts.
    choices = "".join(
        f'<input class="sr view-choice" id="show-{key}" type="radio" name="page" '
        f'value="{key}" aria-label="{label}" aria-controls="{key}">'
        for key, label in views.items()
    )

    def switch_to(key, label=None):
        title = label or views[key]
        return (
            f'<a href="#{key}" data-view="{key}">{title}</a>'
            f'<label for="show-{key}" class="view-label">{title}</label>'
        )

    back = switch_to("axis", "回到行动总览 ↑")
    css = (HERE / "axis.css").read_text(encoding="utf-8")
    js = (HERE / "axis.js").read_text(encoding="utf-8")
    e = {
        k: escape(guide[k])
        for k in (
            "event",
            "title",
            "rule",
            "summary",
            "deadline",
            "team",
            "opening",
            "status",
            "cue",
            "setup",
        )
    }
    tab = byline = ""
    if credit:
        label = escape(credit)
        tab = f"{label} | "
        byline = (
            '<span class="planner" title="提案时声明的模型，仅供识别">'
            f'排轴模型 <bdi>{label}</bdi></span>'
        )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{tab}{e["event"]} · {e["title"]}</title><style>{css}</style></head><body><main>
<header class="mast"><div><h1>积分挑战 <em>{e["event"]}</em><span class="sep"> / </span>{e["title"]}</h1><p>{e["rule"]} <i></i> <b>{e["summary"]}</b>{byline}</p></div><div class="deadline">{e["deadline"]}</div></header>
{choices}<nav aria-label="排轴导航"><div class="teams">{switch_to("axis")}</div><div class="more">{switch_to("roster")}{switch_to("score")}</div></nav>
<section id="axis" class="sheet {mode}{" has-formation" if by_seat else ""}"><div class="axis-title"><div><h2>{e["team"]}</h2><p>{e["opening"]}</p></div><div class="axis-options">{switch}<div class="key"><span class="k1">辅助</span><span class="k2">削弱</span><span class="k3">攻击</span><span class="k4">主炮</span></div></div></div>
<div class="replayline"><b>{e["status"]}</b><span>{e["cue"]}</span>{switch_to("roster", "完整配装 ↗")}</div>
<div class="frame"><table class="axis"><caption class="sr">每次行动的角色、站位、技能和目标</caption>{columns}<thead>{table_head(header, by_seat)}</thead>{"".join(rows)}</table></div><div class="axisfoot">点回合名可展开操作提示。</div></section>
<section class="below" id="roster">
<div class="kit-toolbar"><h2>配队与技能</h2><span class="kit-hint">点角色查看单人配装</span>
<div class="kit-mode axis-mode" role="group" aria-label="配队查看方式" hidden>
<button type="button" data-kit="all" aria-pressed="true">全队对照</button>
<button type="button" data-kit="one" aria-pressed="false">单人配装</button></div></div>
<p class="kit-intro">{e["setup"]}</p>{roster}<p>{back}</p></section>
<section class="below" id="score"><h2>分数线</h2>{score}<p>{back}</p></section>
</main><script>{js}</script></body></html>"""
