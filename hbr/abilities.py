"""Bind a usable root skill to explicit actions. Reject the whole skill on unknown effects."""

from dataclasses import dataclass
from math import isclose, isfinite

from .ex_candidates import ELEMENTS, WEAPONS, direct_sp
from .files import integer, label
from .ex_flow import limit
from .panel import SIX

TARGET = {
    "Single": "enemy",
    "All": "enemy",
    "Self": "self",
    "AllyFront": "front",
    "AllySub": "bench",
    "AllyAll": "all",
    "AllySingle": "ally",
    "AllySingleWithoutSelf": "other",
    "AllyAllWithoutSelf": "others",
    "AllyFrontWithoutSelf": "front_others",
    "Field": "field",
}
COMMAND = "AttackUpIncludeNormal"
ATTACKS = {"AttackSkill", "DamageRateChangeAttackSkill"}
ATTACK_BUFFS = {
    "AttackUp",
    "MindEye",
    "CriticalRateUp",
    "CriticalDamageUp",
    "Funnel",
    "DamageRateUp",
    "BuffCharge",
}
DEBUFFS = {"DefenseDown", "Fragile"}
STATUS = ATTACK_BUFFS | DEBUFFS | {"DefenseUp", "Morale"}
HEALS = {"HealDp", "ReviveDp"}


def require(test, message):
    if not test:
        raise ValueError(message)


def number(value, low=0, high=10**9):
    require(
        type(value) in (int, float) and isfinite(value) and low <= value <= high,
        "技能数值超出支持范围",
    )
    return value


def whole(value, low=1, high=99):
    value = number(value, low, high)
    require(int(value) == value, "技能点数不是整数")
    return int(value)


def element(p):
    elems = p["elements"]
    require(
        isinstance(elems, list) and len(elems) <= 1 and all(k in ELEMENTS for k in elems),
        "复合或特殊属性",
    )
    return elems[0] if elems else None


def timing(part, index):
    hits = part["hits"]
    if not index:
        require(hits == [], "主效果时机未知")
        return 1, 0
    require(isinstance(hits, list) and len(hits) == 1, "附加效果时机未知")
    h = hits[0]
    n = integer(h["id"], "效果顺序", 1, 99)
    require(h["power_ratio"] == 0, "附加效果含未支持的攻击")
    if h["type"] == "Main" and n == 99:
        return 2, 0
    require(h["type"] in ("Before", "After") and n < 99, "未支持的逐段触发")
    return (0 if h["type"] == "Before" else 3), n


def check_attack(raw, p):
    n = integer(raw["hit_count"], "攻击段数", 1, 98)
    if p["skill_type"] == "AttackSkill":
        require(p["value"] == [0, 0], "普攻型技能带特殊倍率")
    require(p["type"] in WEAPONS and p["target_type"] in ("Single", "All"), "攻击类型不明")
    require(raw["target_type"] == p["target_type"], "攻击目标不一致")
    require(
        p["parameters"].keys() <= set(SIX)
        and sum(number(v, 0, 100) for v in p["parameters"].values()) > 0,
        "缺少攻击参照",
    )
    require(
        p["power"][1] >= p["power"][0] > 0
        and p["effect"]["category"] == "None"
        and p["effect"]["exitCond"] == "None"
        and p["effect"]["exitVal"] == [0, 0]
        and p["effect"]["limitType"] == "None"
        and not p["effect"]["ir"],
        "攻击本体附带特殊条件",
    )
    require(number(p["diff_for_max"]) > 0, "攻击上限未知")
    for key in ("dp", "hp", "dr"):
        require(number(p["multipliers"][key]) > 0, "特殊分层倍率")
    if p["skill_type"] == "DamageRateChangeAttackSkill":
        require(p["cond"] == "IsHitWeak()" and min(p["value"]) > 0, "未支持的攻击分支")
    hits = raw["hits"]
    require(isinstance(hits, list), "本体段数未知")
    if hits:
        require(
            len(hits) == n
            and all(
                h["type"] == "Main"
                and type(h["id"]) is int
                and h["id"] == j
                and number(h["power_ratio"], 0, 1) > 0
                for j, h in enumerate(hits, 1)
            )
            and isclose(sum(h["power_ratio"] for h in hits), 1, abs_tol=1e-5),
            "本体段序不明确",
        )


def match_style(part, attributes):
    cond = part.get("target_condition")
    if not cond:
        return True
    for attr in ELEMENTS:
        prefix = f"IsNatureElement({attr})"
        if cond in (prefix, prefix + "==1", prefix + "==0"):
            return (attr in attributes) == (cond != prefix + "==0")
    raise ValueError("未支持的风格属性限制")


def check_effect(p, root):
    kind, target, fx = p["skill_type"], TARGET.get(p["target_type"]), p["effect"]
    require(target, "效果目标未知")
    attr = element(p)
    if p.get("target_condition"):
        require(kind in ATTACK_BUFFS and target in ("all", "front"), "技能目标限制不明")
        match_style(p, ())
    end, mode = fx["exitCond"], fx["limitType"]
    n, extra = fx["exitVal"]
    integer(n, "持续时间", 0, 99)
    require(not extra and not fx["ir"], "无法确认持续时间或触发方式")
    number(p["diff_for_max"])
    require(
        fx.get("category") == "None"
        or (kind == "DefenseUp" and fx.get("category") == "DefenseUp_Turn"),
        "未支持的增益分类",
    )
    if target in ("ally", "other"):
        require(root == target, "单体选择目标不一致")
    if kind in DEBUFFS:
        require(
            target == root == "enemy"
            and mode == "Default"
            and ((end == "EnemyTurnEnd" and n) or (end == "Eternal" and not n)),
            "只处理敌方确定的限时或永久减益",
        )
        if kind == "DefenseDown":
            layers = p["multipliers"]
            require((layers["dp"], layers["hp"]) in ((1, 1), (1, 0), (0, 1)), "降防范围不清")
    elif kind == "Zone":
        require(
            target == "field"
            and attr
            and mode == "None"
            and p["power"][0] >= 1
            and ((end == "Eternal" and not n) or (end == "PlayerTurnEnd" and n)),
            "领域条件不明",
        )
    else:
        require(target not in ("field", "enemy"), "需要我方对象")
        if kind == COMMAND:
            require(
                target == root == "front"
                and end == "PlayerTurnEnd"
                and n == 1
                and mode == "None"
                and not attr,
                "指挥行动形态不符",
            )
        elif kind == "BuffCharge":
            require(not attr and end == "Count" and n == 1 and mode == "None", "蓄力效果不明")
        elif kind in ATTACK_BUFFS:
            require(
                (end == "Count" and n == 1 and mode == "Default")
                or (end == "PlayerTurnEnd" and n and mode == "Only"),
                "未支持的攻击增益叠加",
            )
            if kind == "Funnel":
                whole(p["power"][0], 1, 20)
                require(p["value"][0] > 0 and not p["diff_for_max"], "连击次数不固定")
        elif kind == "DefenseUp":
            require(
                end == "EnemyTurnEnd" and n and mode == "Default" and max(p["power"]) < 1,
                "防御增益条件不明",
            )
        elif kind == "Morale":
            require(end == "Eternal" and not n and mode == "None", "士气附带条件")
            whole(p["power"][0], 1, 10)
        else:
            require(end == mode == "None" and not n, "瞬时效果附带条件")
            if kind == "AdditionalTurn":
                require(target in ("self", "front") and p["power"][0] == 1, "追加来源未知")
            elif kind == "HealEp":
                require(target == "self" and not p["diff_for_max"], "未知 EP 回复")
                whole(p["power"][0])
            elif kind == "HealSp":
                require(
                    target in ("self", "front", "all", "others", "ally", "other")
                    and not p["diff_for_max"],
                    "无法解析 SP 回复",
                )
                whole(p["power"][0])
                whole(p["value"][0], 0)
            elif kind == "OverDrivePointUp":
                require(target == "self" and not p["diff_for_max"], "无法解析固定 OD 回复")
                whole(p["power"][0] * 10000, 1, 50000)
            else:
                require(kind in HEALS, "尚未支持该技能效果")
        require(not attr or kind in ATTACK_BUFFS, "未覆盖该属性限制")
        if p["diff_for_max"]:
            params = p["parameters"]
            require(params["wis"] == sum(params.values()) == 1, "增益或回复并非纯智力参照")


@dataclass(frozen=True)
class Ability:
    raw: dict
    before: tuple
    after: tuple
    attack: dict | None
    effect: bool
    extra: str | None
    refund: dict | None
    od: int
    uses: int
    rank: int
    ep_gain: int
    command: bool
    charged_heal: dict | None

    @property
    def ep(self):
        return self.raw["consume_type"] == "Ep"

    @property
    def key(self):
        return self.raw["label"]

    @property
    def cost(self):
        return self.raw["sp_cost"]

    @property
    def target(self):
        return TARGET[self.raw["target_type"]]

    @property
    def cooldown(self):
        return self.raw.get("interval_turn", 0)

    def spec(self, catalog):
        kind = "attack" if self.attack else "support"
        if any(p["skill_type"] in DEBUFFS for p in self.raw["parts"]):
            kind = "weak"
        elif self.attack and self.attack["multipliers"]["hp"] > 1:
            kind = "finish"
        spec = dict(
            name=catalog.title("skill", self.raw),
            cost=self.cost,
            target=self.target,
            kind=kind,
            hits=self.raw["hit_count"] if self.attack else 0,
            effect=self.effect,
            cooldown=self.cooldown,
            od=self.od,
        )
        if self.ep:
            spec["resource"] = "ep"
        if self.ep_gain:
            spec["gain_ep"] = self.ep_gain
        if self.uses < 999:
            spec["uses"] = self.uses
        if self.extra:
            spec["extra"] = self.extra
        if self.refund:
            spec["refund"] = self.refund
        return spec


def charge_branches(raw):
    """Keep the root's cost, CT and uses. Only the extra heal may depend on charge."""
    if len(raw["parts"]) != 1 or raw["parts"][0]["skill_type"] != "SkillCondition":
        return raw, None
    p = raw["parts"][0]
    require(
        p["cond"] == "IsCharging()"
        and not p["target_condition"]
        and not p["hit_condition"]
        and p["target_type"] == raw["target_type"] == "AllyAll"
        and len(p["strval"]) == 2,
        "未知条件分支",
    )
    charged, base = p["strval"]
    shared = ("target_type", "sp_cost", "consume_type", "hit_count", "use_count", "max_level")
    for branch in (charged, base):
        require(
            branch.get("is_strval") is True
            and branch.get("passive") is None
            and all(branch[k] == raw[k] for k in shared)
            and not any(
                branch.get(k)
                for k in (
                    "cond",
                    "overwrite_cond",
                    "card_form",
                    "iuc_cond",
                    "interval_turn",
                    "overwrite",
                    "hits",
                )
            ),
            "分支资源或条件不一致",
        )
    parts = base["parts"]
    require(
        [x["skill_type"] for x in parts] == ["BuffCharge", "HealSp"]
        and len(charged["parts"]) == 3
        and charged["parts"][-1]["skill_type"] == "HealDp"
        and all(
            a | {"label": ""} == b | {"label": ""}
            for a, b in zip(parts, charged["parts"][:2], strict=True)
        )
        and all(x["target_type"] == raw["target_type"] for x in charged["parts"]),
        "蓄力分支带有其他变化",
    )
    return raw | {"parts": charged["parts"]}, charged["parts"][-1]


def bind(raw):
    label(raw["label"])
    raw, charged_heal = charge_branches(raw)
    # All six actors are alive in this model. A cost override in extra turns
    # is accepted only when the action is restricted to non-extra windows.
    cond = raw.get("cond") or ""
    require(cond in ("", "CountBC(IsPlayer())>1"), "技能前提未覆盖")
    require(raw["consume_type"] in ("Sp", "Ep"), "未知技能资源")
    overwrite = (raw.get("overwrite_cond") or "").replace(" ", "")
    require(
        (not overwrite and not raw.get("overwrite"))
        or (
            overwrite == "CountBC(IsPlayer()==1&&SpecialStatusCountByType(20)>0)>0"
            and raw["consume_type"] == "Sp"
            and raw["overwrite"] > 0
        ),
        "费用分支未覆盖",
    )
    shape = raw | dict(cond="", overwrite_cond="", consume_type="Sp")
    require(direct_sp(shape) and raw["parts"], "技能资源或分支不适用")
    integer(raw.get("interval_turn", 0), "冷却", 0, 99)
    root = TARGET.get(raw["target_type"])
    require(root, "技能目标未知")
    # As in v1, use only the listed upgrade ceiling and surface actual selections.
    uses = limit(raw)
    if raw["use_count"] != -1:
        integer(uses, "使用上限", 1, 99)
    events = []
    ep_gain = 0
    command = raw["parts"][0]["skill_type"] == COMMAND
    if command:
        require(len(raw["parts"]) == 1 and not raw["sp_cost"], "未知指挥行动")
    status = False
    od = 0
    extra = refund = attack = None
    for i, p in enumerate(raw["parts"]):
        kind = p["skill_type"]
        condition = (p.get("hit_condition") or "").replace(" ", "")
        require(
            not condition
            or (kind == "AdditionalTurn" and condition == "SpecialStatusCountByType(20)==0"),
            "触发时机不明",
        )
        require(
            not (
                p.get("sstl")
                or p.get("strval") not in (None, [], [-1, -1])
                or (p.get("target_condition") and kind in ATTACKS)
                or p.get("cond")
                and kind != "DamageRateChangeAttackSkill"
            ),
            "不能假定条件技能生效",
        )
        element(p)
        for field in ("power", "growth", "value"):
            require(len(p[field]) == 2, "技能参数不完整")
            for v in p[field]:
                number(v)
        when = timing(p, i)
        if kind in ATTACKS:
            require(i == 0, "不能合并额外攻击")
            check_attack(raw, p)
            attack = p
            continue
        check_effect(p, root)
        status |= kind in STATUS
        if kind == "AdditionalTurn":
            require(not extra, "重复追加")
            extra = TARGET[p["target_type"]]
        elif kind == "HealEp":
            require(not ep_gain, "不能合并多次 EP 回复")
            ep_gain = int(p["power"][0])
        elif kind == "OverDrivePointUp":
            od += whole(p["power"][0] * 10000, 1, 50000)
        elif kind == "HealSp":
            require(not refund, "多重回复")
            target = TARGET[p["target_type"]]
            refund = dict(
                to="target" if target in ("ally", "other") else target, value=int(p["power"][0])
            )
            if p["value"][0]:
                refund["cap"] = int(p["value"][0])
        else:
            events.append((when, p))
    require(root != "field" or any(p["skill_type"] == "Zone" for p in raw["parts"]), "技能对象缺失")
    if root in ("ally", "other"):
        require(any(TARGET[p["target_type"]] == root for p in raw["parts"]), "单体目标不明确")
    events.sort(key=lambda e: e[0])
    before = tuple(p for t, p in events if not attack or t[0] == 0)
    after = tuple(p for t, p in events if attack and t[0] > 0)
    # Debuffs use their floor. Do not require training just for incidental damage.
    debuffs = any(p["skill_type"] in DEBUFFS for _, p in events)
    trained = (
        attack
        and any(attack["growth"])
        and (
            not debuffs
            or attack["multipliers"]["hp"] > 1
            or attack["multipliers"]["dp"] > 1
            or attack["skill_type"] == "DamageRateChangeAttackSkill"
        )
    ) or any(
        p["skill_type"] in (ATTACK_BUFFS | HEALS) and p["diff_for_max"] and any(p["growth"])
        for _, p in events
    )
    return Ability(
        raw,
        before,
        after,
        attack,
        status,
        extra,
        refund,
        od,
        uses,
        integer(raw["max_level"], "技能等级上限", 1, 99) if trained else 1,
        ep_gain,
        command,
        charged_heal,
    )
