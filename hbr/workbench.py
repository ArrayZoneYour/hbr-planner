"""Prepare an offline, editable view of a local save without altering it."""

import json
from pathlib import Path

from .account import review_account
from .catalog import indexed
from .files import load, write
from .panel import charm_slot, item_slot
from .portraits import PROJECT, thumbnail_name


def subset(row, fields):
    return {key: row[key] for key in fields.split() if key in row}


def cost_evidence(skill):
    """Project only one conditional layer, with no descriptions or combat payloads."""
    fields = "sp_cost consume_type target_type hit_count use_count interval_turn"
    part_keys = "skill_type target_type cond hit_condition target_condition"
    evidence = subset(skill, fields)
    evidence["parts"] = []
    for part in skill.get("parts", []):
        row = subset(part, part_keys)
        if part.get("skill_type") == "SkillCondition":
            choices = part.get("strval")
            if isinstance(choices, list) and len(choices) == 2:
                row["strval"] = []
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    child = subset(choice, fields + " id is_strval cond")
                    if choice.get("passive") is not None:
                        child["passive"] = True
                    child["parts"] = [subset(p, part_keys) for p in choice.get("parts", [])]
                    row["strval"].append(child)
        evidence["parts"].append(row)
    return evidence


def card(row):
    result = subset(row, "label chara_label chara name tier team role elements")
    result["image"] = thumbnail_name(row)
    result["skills"] = []
    for skill in row["skills"]:
        entry = subset(skill, "label name passive sp_cost consume_type")
        if skill.get("consume_type") == "Sp" and skill.get("sp_cost") == -1:
            entry.update(cost_evidence(skill))
        result["skills"].append(entry)
    return result


def option(effect, keys):
    """Keep only a visible description for distinguishing passive roll choices."""
    selected = subset(effect, keys)
    if effect.get("type") == "PassiveSkill" and effect.get("skill"):
        selected["skill"] = subset(effect["skill"], "desc")
    return selected


def tables(data, *, reader=load):
    """Keep the fields used by the editor. Never walk the input directory."""
    selected = {}
    for name in ("styles", "zhTW", "accessories", "boosters", "chips"):
        path = data / (name + ".json")
        if name != "styles" and not path.exists():
            continue
        if path.is_symlink():
            raise ValueError("请提供普通 JSON 文件")
        raw = reader(path)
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
                        [option(e, keys) for e in options] for options in row.get("rng_eff", [])
                    ]
                if row["label"].startswith("Acc.Orb"):
                    item["skill"] = [subset(s, "label name") for s in row.get("skill", [])]
                items.append(item)
            selected[name] = items
    if not selected["styles"]:
        raise ValueError("风格表为空")
    return selected


def example_matches(account):
    """A byte-for-byte copy or a reformatted example is still only an example."""
    example = PROJECT / "examples" / "account.json"
    if example.parent.is_symlink() or example.is_symlink() or not example.is_file():
        raise ValueError("无法核对示例，请恢复原始示例文件")
    return account == load(example)


def check_account(data, account_path):
    """Summarize locally. Do not print individual holdings or infer the player's identity."""
    return check_snapshot(load(account_path), tables(Path(data)))


def check_snapshot(account, parts):
    """Validate the exact objects used for a check or an optional private copy."""
    styles = indexed(parts["styles"])
    stock = review_account(account, styles)
    owned = [styles[k] for k, row in account["styles"].items() if row["owned"]]
    people = {row["chara_label"] for row in styles.values()}
    if set(account.get("characters", {})) - people:
        raise ValueError("角色不在当前风格表，请核对资料版本")
    if set(account.get("squad_sync", {})) - {row.get("team") for row in styles.values()}:
        raise ValueError("部队不在当前风格表，请核对同步等级")
    for key in account.get("skill_state", {}):
        who, field = key.split("|")
        if who not in (styles if field == "slots" else people):
            raise ValueError("技能格或大师技能的角色与风格表不符")
    equipment = account.get("equipment", {})
    items = {}
    for category in ("accessories", "boosters", "chips"):
        for key, item in indexed(parts.get(category, [])).items():
            if key in items:
                raise ValueError("装备表有重复标识")
            items[key] = dict(item, kind=category)
    for key in account.get("orb_activation", {}):
        who, item = key.split("|")
        if who not in people or item not in items or not item.startswith("Acc.Orb"):
            raise ValueError("请核对角色和宝玉技能，确认饰品表已加载")
    unchecked = 0
    for group, entries in equipment.items():
        for row in entries:
            base, sep, amount = row["item_id"].partition("@")
            if base not in items:
                raise ValueError("装备不在本地资料中，请核对饰品、增幅器与芯片表")
            raw = items[base]
            slot = item_slot(raw)
            if group != slot and not (group == "module" and slot in ("booster", "chip")):
                raise ValueError("装备分类与本地资料不匹配")
            if sep:
                if slot != "charm" or not amount:
                    raise ValueError("请核对吊饰的实际数值")
                charm_slot(raw, amount)
            elif row["quantity"] and row.get("count_status") != "unknown":
                rolls = row.get("rolls", [])
                options = raw.get("rng_eff", [])
                if not rolls and options:
                    unchecked += 1
                elif len(rolls) != len(options) or any(
                    n >= len(choices) for n, choices in zip(rolls, options)
                ):
                    raise ValueError("随机词条与资料表不符，请逐件核对")
    same = example_matches(account)
    return {
        "matches_example": same,
        "characters_owned": len({row["chara_label"] for row in owned}),
        "styles_owned": len(owned),
        "styles_recorded": len(account["styles"]),
        "equipment_rows": sum(len(rows) for rows in equipment.values()),
        "equipment_minimum": sum(stock.values()),
        "items_missing_rolls": unchecked,
        "orb_skills_learned": sum(v is True for v in account.get("orb_activation", {}).values()),
        "note": (
            "与示例完全相同。用于本人排轴前请先确认。"
            if same
            else "存档结构与资料标识已检查。请确认持有、孔位和实际养成。"
        ),
    }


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
    example = PROJECT / "examples" / "account.json"
    if account_path is None:
        account, mode = {"styles": {}}, "blank"
    else:
        mode = "starter" if Path(account_path).absolute() == example else "personal"
        if mode == "starter" and (example.is_symlink() or example.parent.is_symlink()):
            raise ValueError("请使用原始示例文件")
        account = load(account_path)
    review_account(account, indexed(selected["styles"]))
    template = (PROJECT / "index.html").read_text(encoding="utf-8")
    template = template.replace('href="', 'href="../').replace(
        'src="workbench.js"', 'src="../workbench.js"'
    )
    state = json.dumps(
        {"tables": selected, "account": account, "mode": mode},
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
    return {
        "page": str(out),
        "mode": mode,
        "note": "在本机打开网页。修改后点「导出账号」，另存新文件。原档不变。",
    }
