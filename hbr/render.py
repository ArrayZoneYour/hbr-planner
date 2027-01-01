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
    roster = "".join(
        f"<div>{icons[m['name']]}<div><b>{escape(m['name'])}　{escape(m['style'])}</b>"
        f"<p>{icon(m, 'support_id', m.get('support_label', '支援'))}{escape(m['kit'])}</p></div></div>"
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
    rows = []
    anchors = set()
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
                or anchor in {"axis", "score", "roster"}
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
    menu = '<a href="#axis">行动总览</a>'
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
<nav aria-label="排轴导航"><div class="teams">{menu}</div><div class="more"><a data-view="roster" href="#roster">配队与技能</a><a data-view="score" href="#score">分数线</a></div></nav>
<section id="axis" class="sheet {mode}{" has-formation" if by_seat else ""}"><div class="axis-title"><div><h2>{e["team"]}</h2><p>{e["opening"]}</p></div><div class="axis-options">{switch}<div class="key"><span class="k1">辅助</span><span class="k2">削弱</span><span class="k3">攻击</span><span class="k4">主炮</span></div></div></div>
<div class="replayline"><b>{e["status"]}</b><span>{e["cue"]}</span><a href="#roster">完整配装 ↗</a></div>
<div class="frame"><table class="axis"><caption class="sr">每次行动的角色、站位、技能和目标</caption>{columns}<thead>{table_head(header, by_seat)}</thead>{"".join(rows)}</table></div><div class="axisfoot">点回合名可展开操作提示。</div></section>
<section class="below" id="roster" hidden><h2>配队与技能</h2><p class="setup">{e["setup"]}</p><div class="kit">{roster}</div><p><a href="#axis">回到行动总览 ↑</a></p></section>
<section class="below" id="score" hidden><h2>分数线</h2>{score}<p><a href="#axis">回到行动总览 ↑</a></p></section>
</main><script>{js}</script></body></html>"""
