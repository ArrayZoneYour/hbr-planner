"""Exact six-seat matching for explicit roster constraints, not a damage ranking."""

from collections import defaultdict

from .account import review_account
from .files import integer, keys, label


def fits(card, owned, slot):
    return (
        card["role"] in slot.get("roles", [card["role"]])
        and card["team"] in slot.get("teams", [card["team"]])
        and card["id"] in slot.get("styles", [card["id"]])
        and card["tier"] in slot.get("tiers", [card["tier"]])
        and ("elements" not in slot or bool(set(slot["elements"]) & set(card["elements"])))
        and set(slot.get("skills", [])) <= set(card["skills"])
        and owned.get("breakthrough") is not None
        and owned["breakthrough"] >= slot.get("min_lb", 0)
    )


def shortlist(catalog, account, spec):
    """After processing a character, at most one of their styles occupies the team.

    For each mask, future legal choices are independent of the chosen prefix.
    This permits keeping only the top k additive preference scores per mask.
    """
    review_account(account, catalog.styles)
    keys(spec, "slots", "prefer limit")
    count = integer(spec.get("limit", 3), "返回数量", 1, 20)
    slots = spec["slots"]
    if not isinstance(slots, list) or len(slots) != 6:
        raise ValueError("请为六个位置提供六组约束")
    for slot in slots:
        keys(slot, "", "roles teams styles tiers elements skills min_lb")
        for k, v in slot.items():
            if k == "min_lb":
                integer(v, "最低突破", 0, 20)
            else:
                if not isinstance(v, list) or not v:
                    raise ValueError(f"{k} 应为非空列表")
                for tag in v:
                    label(tag)
    prefer = spec.get("prefer", {})
    if not isinstance(prefer, dict):
        raise ValueError("偏好为风格 ID 到权重的映射")
    for sid, value in prefer.items():
        if sid not in catalog.styles:
            raise ValueError(f"未知风格 {sid}")
        integer(value, "偏好权重", -1000, 1000)
    by_char = defaultdict(list)
    counts = [0] * 6
    for sid, rec in sorted(account["styles"].items()):
        if not rec["owned"]:
            continue
        card = catalog.style(sid)
        for i, slot in enumerate(slots):
            if fits(card, rec, slot):
                by_char[card["character"]].append((i, sid, prefer.get(sid, 0)))
                counts[i] += 1
    states = {0: [(0, ("",) * 6)]}
    for char in sorted(by_char):
        nxt = defaultdict(list)
        for mask, rows in states.items():
            nxt[mask].extend(rows)
            for index, sid, weight in by_char[char]:
                bit = 1 << index
                if bit & mask:
                    continue
                for score, row in rows:
                    nxt[mask | bit].append((score + weight, row[:index] + (sid,) + row[index + 1 :]))
        states = {
            mask: sorted(values, key=lambda pair: (-pair[0], pair[1]))[:count]
            for mask, values in nxt.items()
        }
    return {
        "eligible_per_slot": counts,
        "basis": "只按显式偏好求和，同分按风格 ID 排序，未验证实战强度。",
        "teams": [
            {"preference": value, "seats": [catalog.style(sid) for sid in seats]}
            for value, seats in states.get(63, [])
        ],
    }
