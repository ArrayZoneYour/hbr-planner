"""Keep only gameplay facts in the local handoff. Reject hidden metadata."""

from collections import Counter

from .accessory_options import validate_option
from .files import integer, keys, label
from .level_growth import SIX

LIMITS = {"SS": 4, "SSR": 4, "S": 10, "A": 20}
KINDS = "module charm ring earring necklace bracelet orb soul chip".split()


def boolean(v):
    if type(v) is not bool:
        raise ValueError("需要布尔值")


def _nums(entry, fields):
    for k, bounds in fields.items():
        if entry.get(k) is not None:
            integer(entry[k], k, *bounds)


def _pairs(entries):
    if not isinstance(entries, dict):
        raise ValueError("需要以游戏 ID 为键的对象")
    for k, v in entries.items():
        yield label(k), v


def review_account(account, styles=None):
    keys(account, "styles", "characters equipment skill_state orb_activation squad_sync")
    for name, record in _pairs(account.get("characters", {})):
        keys(record, "", "level reincarnation title_rank")
        _nums(record, {"level": (1, 200), "reincarnation": (0, 20), "title_rank": (1, 15)})
    for sid, record in _pairs(account["styles"]):
        keys(
            record,
            "owned",
            "breakthrough style_level blossomed latent_levels latent_nodes orb_complete",
        )
        boolean(record["owned"])
        if styles is not None and sid not in styles:
            raise ValueError(f"资料表不含 {sid}，请核对版本和风格 ID")
        maximum = 20 if styles is None else LIMITS[styles[sid]["tier"]]
        _nums(record, {"breakthrough": (0, maximum), "style_level": (0, 200)})
        for field in ("orb_complete", "blossomed"):
            if record.get(field) is not None:
                boolean(record[field])
        if "latent_nodes" in record and "latent_levels" in record:
            raise ValueError("潜能等级和旧格式的直接加值不能同时填写")
        nodes = "latent_nodes" in record
        for stat, n in _pairs(record.get("latent_nodes" if nodes else "latent_levels", {})):
            if stat not in SIX:
                raise ValueError(f"{sid} 的潜能项未知")
            integer(n, "潜能", 0, 15 if nodes else 100)
    for k in ("skill_state", "orb_activation"):
        values = account.get(k, {})
        if not isinstance(values, dict):
            raise ValueError(f"{k} 需要键值对")
        for key, v in values.items():
            first, second = key.split("|")
            label(first)
            label(second)
            if k == "skill_state" and second not in ("master", "slots"):
                raise ValueError("只支持大师技能和技能格记录")
            if v is None:
                continue
            if k == "skill_state" and second == "slots":
                integer(v, "技能格", 1, 12)
            else:
                boolean(v)
    for squad, n in _pairs(account.get("squad_sync", {})):
        integer(n, "部队等级", 1, 3)
    stock = Counter()
    for slot, items in _pairs(account.get("equipment", {})):
        if slot not in KINDS or not isinstance(items, list):
            raise ValueError(f"不支持装备类别 {slot}")
        for item in items:
            keys(item, "item_id quantity", "soul_level rolls options count_status")
            ident = label(item["item_id"])
            count = integer(item["quantity"], "装备数量", 0, 99999)
            if item.get("count_status", "exact") not in ("exact", "unknown", "at_least"):
                raise ValueError("物品数量状态未知")
            if item.get("count_status") != "unknown":
                stock[ident] += count
            if "soul_level" in item:
                integer(item["soul_level"], "魂等级", 0, 5)
            for n in item.get("rolls", []):
                integer(n, "装备词条编号", 0, 999)
            for gem in item.get("options", []):
                keys(gem, "state", "stat value")
                if gem["state"] not in ("open", "locked", "pending"):
                    raise ValueError("装备格状态未知")
                if gem.get("stat") is None and gem["state"] != "open":
                    if gem.get("value") is not None:
                        raise ValueError("装备数值缺少对应属性")
                    continue
                validate_option(
                    gem["stat"], gem.get("value"), pending=gem["state"] != "open", zero_six=True
                )
    return stock
