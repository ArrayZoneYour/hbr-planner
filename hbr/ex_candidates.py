"""Generate starting lineups from the actual encounter and owned root skills.

No timing, damage, gear or gauge is assumed. Positions and roles are deliberately
not assigned. A verified proposal still needs a separate combat model.
"""

from collections import defaultdict

from .account import review_account
from .files import digest, integer, pretty, write
from .loadout import slots
from .score import calculator, encounter

ELEMENTS = {"Fire": "火", "Ice": "冰", "Thunder": "雷", "Light": "光", "Dark": "暗"}
WEAPONS = {"Slash": "斩", "Stab": "突", "Strike": "打"}
TYPES = {**ELEMENTS, **WEAPONS}
# Favor complementary effects, never require any one of them or a specific style.
ALLY = {
    "AttackUp": "攻击提升", "CriticalRateUp": "暴击率", "CriticalDamageUp": "暴击伤害",
    "MindEye": "心眼", "HealDp": "回复 DP", "ReviveDp": "修复 DP",
    "HealSp": "回复 SP", "AdditionalTurn": "追加行动", "DefenseUp": "防御提升",
    "RemoveDebuff": "解除弱化", "Funnel": "连击", "Morale": "士气",
}
FOE = {"DefenseDown": "降防", "Fragile": "脆弱", "ResistDown": "降抗", "AttackDown": "降攻"}
ALLY_TARGETS = {
    "AllySingle", "AllySingleWithoutSelf", "AllyAll", "AllyFront", "AllySub",
    "AllyFrontWithoutSelf", "AllyAllWithoutSelf",
}
ENEMIES = {"All", "Single"}


def weaknesses(battle):
    """Keep the resistance of each enemy separate, including non-elemental types."""
    if not battle["b"] or len(battle["b"]) != len(battle["bn"]):
        raise ValueError("请核对敌人和弱点资料")
    result = []
    for enemy in battle["bn"]:
        seen = {}
        for key, n in enemy["r"]:
            if key not in TYPES:
                continue
            if key in seen or type(n) not in (int, float):
                raise ValueError("敌方属性数值重复或不明")
            seen[key] = n
        result.append({key: n for key, n in seen.items() if n < 0})
    return result


def direct_sp(raw):
    if any(raw.get(k) for k in ("is_strval", "cond", "card_form", "overwrite_cond", "iuc_cond")):
        return False
    if raw.get("passive") is not None or raw.get("consume_type") != "Sp":
        return False
    uses = raw.get("use_count")
    if type(uses) is not int and not (
        isinstance(uses, list) and uses and all(type(n) is int and n != 0 for n in uses)
    ):
        return False
    return (
        uses != 0 and type(raw["sp_cost"]) is int and 0 <= raw["sp_cost"] <= 99
        and not any(
            p["skill_type"] in ("SkillSwitch", "SkillCondition", "SkillRandom")
            for p in raw["parts"]
        )
    )


def options(catalog, owned):
    """Main style plus owned same-character roots. Omit uncertain unlocks."""
    family = defaultdict(list)
    for source in sorted(owned):
        card = catalog.styles[source]
        for ref in card["skills"]:
            raw = catalog.skills[ref["label"]]
            if not direct_sp(raw):
                continue
            family[card["chara_label"]].append((source, raw))
    books = {}
    for sid in sorted(owned):
        skills = {}
        who = catalog.styles[sid]["chara_label"]
        for source, row in family[who]:
            if source == sid:
                skills[row["label"]] = (source, row)
            elif row.get("is_restricted") in (False, 0):
                skills.setdefault(row["label"], (source, row))
        books[sid] = list(skills.values())
    return books


def inspect(row, focus):
    """Read direct effects only. Do not count self ailments as enemy debuffs."""
    effects = set()
    power = 0
    attack = False
    for part in row["parts"]:
        if any(part.get(k) for k in ("cond", "target_condition", "hit_condition")):
            continue
        kind = part["skill_type"]
        target = part["target_type"]
        elements = part.get("elements") or []
        if focus in ELEMENTS and elements and focus not in elements:
            continue
        scope = "／".join(ELEMENTS[k] for k in elements if k in ELEMENTS)
        if kind == "AttackSkill" and target in ENEMIES:
            if focus and focus not in elements and focus != part.get("type"):
                continue
            attack = True
            power = max(power, part["power"][0])
            effects.add("攻击")
            for key, text in (("hp", "对 HP 加成"), ("dp", "对 DP 加成"), ("dr", "破坏率加成")):
                if part.get("multipliers", {}).get(key, 0) > 1:
                    effects.add(text)
        elif kind in FOE and target in ENEMIES:
            effects.add(scope + FOE[kind])
        elif kind in ALLY and target in ALLY_TARGETS:
            effects.add(scope + ALLY[kind])
        elif kind == "Zone" and target == "Field" and focus in elements:
            effects.add("领域")
        elif kind == "OverDrivePointUp" and target == "Self" and part["power"][0] > 0:
            effects.add("OD 增加")
    return effects, attack, power


def choose(catalog, books, eligible, owned, account, focus):
    """Start with an attack, then diversify the skills that fit in real slots."""
    pool = {}
    for sid in eligible:
        cards = []
        for source, raw in books[sid]:
            effects, attack, power = inspect(raw, focus)
            if effects:
                cards.append((source, raw, effects, attack, power))
        if cards:
            pool[sid] = cards
    picked = []
    covered = set()
    while len(picked) < 6:
        best = None
        for sid, cards in pool.items():
            card = catalog.styles[sid]
            # Start with base power. Later choices favor newly covered effects.
            for sk in cards:
                source, raw, effects, attack, power = sk
                if not picked and not attack:
                    continue
                rank = (
                    power if not picked else len(effects - covered),
                    card["tier"] in ("SS", "SSR"),
                    len(effects),
                    attack,
                    power,
                    owned[sid]["breakthrough"],
                    source == sid,
                    -raw["sp_cost"],
                )
                if best is None or rank > best[0]:
                    best = rank, sid, sk
        if not best:
            return None
        _, sid, first = best
        card = catalog.styles[sid]
        cap = slots(account, card)
        selected = [first]
        covered.update(first[2])
        while len(selected) < cap:
            extra = max(pool[sid], key=lambda s: len(s[2] - covered))
            if not extra[2] - covered:
                break
            selected.append(extra)
            covered.update(extra[2])
        skills = []
        for source, row, effects, _, _ in selected:
            skills.append({
                "id": row["label"], "name": catalog.title("skill", row), "source": source,
                "base_sp": row["sp_cost"], "target": row["target_type"],
                "effects": sorted(effects), "base_hits": row["hit_count"],
                "cooldown": row.get("interval_turn", 0), "use_count": row.get("use_count"),
            })
        picked.append({
            "style": sid, "name": catalog.char_name(card), "title": catalog.title("card", card),
            "character": card["chara_label"], "breakthrough": owned[sid]["breakthrough"],
            "elements": card["elements"], "slots": cap, "skills": skills,
        })
        pool = {
            k: v for k, v in pool.items()
            if catalog.styles[k]["chara_label"] != card["chara_label"]
        }
    return picked


def thresholds(facts, rule, target):
    """A score requirement, never a prediction for a recommended team."""
    choice = facts["rules"].get(rule, {})
    ends = facts["calc"]["rtl"]
    limit = choice["arg"] if choice.get("type") == "LimitTurnCount" else ends[-1]
    turns = sorted({min(t, limit) for t in ends})
    result = []
    for turn in turns:
        points = calculator(facts, turn, rule)
        damage = None
        if points.evaluate(10**14)["score"] >= target:
            damage = points.threshold(target)["damage"]
        result.append({"through_turn": turn, "required_damage": damage})
    return result


def propose(catalog, account, edition, at, rule=None, target=None):
    review_account(account, catalog.styles)
    event = integer(edition, "期数", 1, 99999)
    facts = encounter(catalog.event(event), "ex", at)
    if rule is None:
        ranked = {k: v["grade"] for k, v in facts["rules"].items() if v["type"] == "RefParamUp"}
        rule = max(ranked, key=ranked.get) if ranked else "none"
    if rule != "none" and rule not in facts["rules"]:
        raise ValueError("这个半期没有指定的规则")
    target = integer(target if target is not None else facts["highest_single"], "目标分", 1)
    held = {k: v for k, v in account["styles"].items() if v["owned"]}
    owned = {k: v for k, v in held.items() if v.get("breakthrough") is not None}
    people = {catalog.styles[k]["chara_label"] for k in owned}
    if len(people) < 6:
        raise ValueError(f"已确认持有和突破的只有 {len(people)} 名不同角色，请先核对存档")
    weak = weaknesses(facts["battle"])
    books = options(catalog, owned)
    candidates = []
    seen = set()
    focuses = list(dict.fromkeys(k for enemy in weak for k in enemy))
    for focus in [*focuses, None]:
        for together in ([True, False] if focus in ELEMENTS else [False]):
            pool = [
                sid for sid in books
                if not together or focus in catalog.styles[sid]["elements"]
            ]
            team = choose(catalog, books, pool, owned, account, focus)
            if not team:
                continue
            key = (focus, tuple(sorted(p["style"] for p in team)))
            if key not in seen:
                seen.add(key)
                candidates.append(dict(focus=focus, same_element=together, members=team))
    return {
        "format": "hbr-ex-candidates-v1",
        "verified": False,
        "edition": event, "at": at, "rule": rule, "target": target,
        "rule_type": facts["rules"].get(rule, {}).get("type"),
        "account_sha256": digest(pretty(account).encode()),
        "tables": {
            k: v for k, v in sorted(catalog.hashes.items())
            if k in {"styles", "skills", "zhTW", "score_attack", "event"}
        },
        "people": len(people), "held_styles": len(held),
        "unknown_breakthrough": len(held) - len(owned),
        "weaknesses": weak, "teams": candidates,
        "thresholds": thresholds(facts, rule, target),
        "limits": "仅供排轴选人。未定站位、支援、装备、技能训练、量表和行动顺序，未模拟伤害。",
    }


def save(out, report):
    write(out / "candidates.json", pretty(report))
    lines = [
        f"EX {report['edition']} ／ 规则 {report['rule']} ／ 目标 {report['target']:,}",
        report["limits"], "",
    ]
    if report["unknown_breakthrough"]:
        lines.append(f"未计入 {report['unknown_breakthrough']} 个尚未确认突破的风格。")
    if not report["teams"]:
        lines.append("目前识别到的直接技能不足以组成六人候选。请用原表核对条件技能与未知突破。")
    for team in report["teams"]:
        key = team["focus"]
        name = TYPES[key] + "弱点" if key else "不限属性"
        lines.append(name + (" · 同属性风格" if team["same_element"] else " · 自由配队"))
        for member in team["members"]:
            skills = "、".join(
                f"{s['name']}（基础 {s['base_sp']} SP）" for s in member["skills"]
            )
            lines.append(f"  {member['name']}「{member['title']}」{member['breakthrough']} 突　{skills}")
        lines.append("")
    lines.append("请让 AI 读 candidates.json 和原存档，按 docs/plan.md 另排并用 check 核对资源。")
    lines.append("计分门槛 · 最高一次行动的伤害，不累计多动。")
    start = 1
    for step in report["thresholds"]:
        end, damage = step["through_turn"], step["required_damage"]
        turns = f"T{end}" if start == end else f"T{start} 至 T{end}"
        lines.append(turns + ("　超出计算范围" if damage is None else f"　{damage:,}"))
        start = end + 1
    write(out / "teams.txt", "\n".join(lines) + "\n")
