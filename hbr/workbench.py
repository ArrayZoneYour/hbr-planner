"""Prepare an offline, editable view of a local save without altering it."""

import json
from pathlib import Path

from .account import review_account
from .catalog import indexed
from .files import load, write
from .portraits import PROJECT, thumbnail_name


def subset(row, fields):
    return {key: row[key] for key in fields.split() if key in row}


def card(row):
    result = subset(row, "label chara_label chara name tier team role elements")
    result["image"] = thumbnail_name(row)
    result["skills"] = []
    for skill in row["skills"]:
        entry = subset(skill, "label name passive sp_cost consume_type")
        entry["parts"] = [subset(p, "skill_type") for p in skill.get("parts", [])]
        result["skills"].append(entry)
    return result


def tables(data):
    """Keep the fields used by the editor. Never walk the input directory."""
    selected = {}
    for name in ("styles", "zhTW", "accessories", "boosters", "chips"):
        path = data / (name + ".json")
        if name != "styles" and not path.exists():
            continue
        if path.is_symlink():
            raise ValueError("请提供普通 JSON 文件")
        raw = load(path)
        if name == "styles":
            selected[name] = [card(r) for r in raw]
        elif name == "zhTW":
            selected[name] = {
                key: subset(raw.get(key, {}), "name")
                for key in ("card", "skill", "booster", "chip", "accessory")
            }
            selected[name]["seraphbooster"] = subset(raw.get("seraphbooster", {}), "boostername")
            selected[name]["seraphsphere"] = subset(raw.get("seraphsphere", {}), "spherename")
            selected[name]["character"] = subset(
                raw.get("character", {}), "lastname middlename firstname"
            )
        else:
            items = []
            for row in raw:
                item = subset(row, "label name")
                if name == "accessories":
                    keys = "type value value_type condition"
                    item["effects"] = [subset(e, keys) for e in row.get("effects", [])]
                    item["rng_eff"] = [
                        [subset(e, keys) for e in options] for options in row.get("rng_eff", [])
                    ]
                if row["label"].startswith("Acc.Orb"):
                    item["skill"] = [subset(s, "label name") for s in row.get("skill", [])]
                items.append(item)
            selected[name] = items
    if not selected["styles"]:
        raise ValueError("风格表为空")
    return selected


def workbench(data, account_path, out):
    """Only create a new private HTML file next to the project's local icon folder."""
    local = PROJECT / "local"
    out = Path(out).absolute()
    if (
        out.parent != local
        or local.is_symlink()
        or local.resolve() != local
        or out.suffix.lower() != ".html"
    ):
        raise ValueError("请在项目 local/ 目录下指定一个新的 .html 文件")
    selected = tables(Path(data))
    account = load(account_path)
    review_account(account, indexed(selected["styles"]))
    template = (PROJECT / "index.html").read_text(encoding="utf-8")
    template = template.replace('href="', 'href="../').replace(
        'src="workbench.js"', 'src="../workbench.js"'
    )
    template = template.replace(
        "手动登记这次打算用的风格和装备。", "正在编辑本机存档的副本。原文件会保留。"
    )
    state = json.dumps(
        {"tables": selected, "account": account},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).replace("<", "\\u003c")
    # Place untrusted text last, inside an inert data block. Only the existing script runs.
    marker = "</body>"
    if template.count(marker) != 1:
        raise ValueError("请检查本机录入页模板")
    write(
        out,
        template.replace(
            marker, f'<script type="application/json" id="initial">{state}</script>\n{marker}'
        ),
    )
    return {"page": str(out), "note": "本页含个人存档。只在本机打开，修改后点「导出账号」。"}
