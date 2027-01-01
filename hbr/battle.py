"""Resolve a single-target EX, one player window at a time. No prescribed front or turn script."""

from collections import Counter
from copy import copy
from dataclasses import dataclass, field as factory
from math import floor

from .abilities import DEBUFFS, HEALS, match_style, number, require
from .combat import Target
from .combat_effects import Damage, effect, tick
from .cost import effective_cost, passive_points
from .ex_candidates import TYPES
from .ex_flow import enemy_actions
from .ex_gear import effects
from .files import integer, keys, label
from .mechanics import advance_cooldowns, incoming, require_ready
from .replay import add_sp


@dataclass(frozen=True)
class Roll:
    roll: float = 1.0
    criticals: bool = False
    jewels: bool = True
    fragile: bool = True


@dataclass
class Position:
    target: Target
    sp: dict
    dp: dict
    morale: dict
    buff: dict
    exceed: int | None
    ep: dict
    debuff: tuple = ()
    field: tuple = ()
    front: tuple = ()
    turn: int = 1
    od: int = 0
    budget: int = 9
    left: int = 0
    level: int = 0
    pending: tuple = ()
    locked: tuple = ()
    natural: bool = False
    fresh: bool = True
    insert: int = 0
    atk: float = 0
    broken_turns: int = 0
    peak: int = 0
    peak_turn: int = 0
    count: int = 0
    cooldowns: dict = factory(default_factory=dict)
    used: Counter = factory(default_factory=Counter)

    def fork(self):
        other = copy(self)
        other.target = copy(self.target)
        for k in ("sp", "ep", "dp", "morale", "buff", "used", "cooldowns"):
            setattr(other, k, getattr(self, k).copy())
        return other


def responses(raw):
    """Only follow known, unconditional turns and the supported incoming power curve."""
    table = {s["id"]: s for s in raw["skills"]}
    require(len(table) == len(raw["skills"]), "敌方技能编号重复")
    patterns = {}
    for layer in ("dp", "hp"):
        if layer not in raw["pattern"]:
            continue
        steps = enemy_actions(raw, layer)
        for step in raw["pattern"][layer]["p"][: len(steps)]:
            require(not step.get("once"), "未覆盖一次性敌方行动")
            for key in step["skill_list"]:
                sk = table[key]
                require(not sk.get("cond") and not sk.get("hits"), "敌方攻击附带条件或分段倍率")
                for p in sk["parts"]:
                    kind = p["skill_type"]
                    fx = p["effect"]
                    require(
                        not any(
                            p.get(k)
                            for k in (
                                "cond",
                                "target_condition",
                                "hit_condition",
                                "elements",
                                "sstl",
                            )
                        ),
                        "未覆盖该敌方技能条件",
                    )
                    require(
                        p["target_type"] == sk["target_type"]
                        and not fx["ir"]
                        and p.get("strval") in (None, [], [-1, -1])
                        and fx["limitType"] == "None",
                        "敌方目标或时机未知",
                    )
                    if kind == "AttackSkill":
                        stats = (
                            {"spr": 1, "con": 2}
                            if sk["target_type"] == "Single"
                            else {"spr": 2, "con": 1}
                        )
                        require(
                            fx["exitCond"] == "None"
                            and p["diff_for_max"] == 1000
                            and {k: v for k, v in p["parameters"].items() if v} == stats
                            and p["multipliers"]["dp"] == 1
                            and not p["hits"]
                            and number(p["power"][0]) > 0,
                            "敌方伤害参照或倍率未覆盖",
                        )
                        integer(sk["hit_count"], "受击段数", 1, 100)
                    elif kind == "GrowlDebuff":
                        require(
                            fx["exitCond"] == "EnemyTurnStart"
                            and fx["exitVal"] == [1, 0]
                            and p["hits"] == [{"type": "Main", "id": 99, "power_ratio": 0}],
                            "无法确认异常持续时机",
                        )
                    else:
                        end = "Eternal" if kind == "AttackUp" else "None"
                        require(
                            kind in ("AttackUp", "HealDpRate")
                            and sk["target_type"] == "Self"
                            and not p["diff_for_max"]
                            and fx["exitCond"] == end
                            and fx["exitVal"] == [0, 0]
                            and not p["hits"],
                            "敌方强化或回复未覆盖",
                        )
                        number(p["power"][0], 0, 1)
        patterns[layer] = steps
    return patterns


def rules(fight, rule, raw, config, defines):
    b = fight["battle"]
    require(
        fight["mode"] == "ex" and b["b"] == [raw["label"]] and len(b["bn"]) == 1,
        "当前只处理单体 EX",
    )
    require(
        b["rdl"] == [0]
        and not b["eg"]
        and min(b["bn"][0]["d"]) > 0
        and len(b["dl"]) == len(b["hl"]) == len(b["al"]) == len(b["rbl"]) == 1
        and min(b["dl"][0], b["hl"][0], b["al"][0], b["rbl"][0]) > 0,
        "未覆盖特殊减伤、额外机制或多层盾",
    )
    require(
        not raw["flags"]["is_invincible"]
        and not raw["extra_gauge"]
        and not raw["bars"]["esp"]
        and all(
            len(raw["bars"][k]) == 1
            and raw["bars"][k][0]["kind"] == layer
            and not raw["bars"][k][0]["inh"]
            for k, layer in (("main", "dp"), ("break", "hp"))
        ),
        "未覆盖无敌、多条血量或额外量表",
    )
    base = raw["base_param"]
    for attr, expected in {
        "dp": b["dl"][0],
        "hp": b["hl"][0],
        "param_border": b["rbl"][0],
        "d_rate": b["bn"][0]["d"][0],
        "max_d_rate": b["bn"][0]["d"][1],
    }.items():
        require(base.get(attr, expected) == expected, "活动数值与敌方资料不一致")
    require(
        not any(base.get(k) for k in ("ini_d_rate", "od_rate", "param_def", "param_diff_rate"))
        and not raw.get("passives"),
        "不支持额外的敌方被动或属性修正",
    )
    for group, points in (("main", "dl"), ("break", "hl")):
        require(
            raw["bars"][group][0].get("v", b[points][0]) == b[points][0], "盾或血条与活动资料不一致"
        )
    require(
        config["constants"]["initial_damage_rate"] == 100
        and config["constants"]["zero_damage_ref_param_diff"] == -1000
        and len(b["bn"][0]["d"]) == 2
        and b["bn"][0]["d"][1] >= 100,
        "破坏率或伤害曲线未知",
    )
    shift = 0
    if rule != "none":
        require(rule in fight["rules"], "本期挑战规则不存在")
        r = fight["rules"][rule]
        require(
            r["type"] == "RefParamUp"
            and r["target"] == "Enemy"
            and not r["parts"]
            and not r["extra"]
            and not r.get("skills")
            and not r.get("roles")
            and r.get("timing", ["None"]) == ["None"]
            and not any(r.get(k) for k in ("term", "interval", "arg2", "str", "str2")),
            "尚未覆盖该挑战效果",
        )
        shift = integer(r["arg"], "敌方能力增幅")
    resists = {}
    for k, v in b["bn"][0]["r"]:
        if k == "AbsorbElementList" and not v:
            continue
        require(k in TYPES and k not in resists and type(v) in (int, float), "未覆盖抗性或吸收")
        resists[k] = v
    source = raw.get("resistances", {}).get("element", {})
    if source:
        require(
            not source.get("absorb_element_list")
            and not source.get("nonelement")
            and all(source.get(k.lower(), 0) == resists.get(k, 0) for k in TYPES),
            "活动抗性与敌人原表不符，或存在吸收",
        )
    od = b["od"]
    cfg = config["asset"]
    require(isinstance(od, dict), "EX 缺少 OD 数据")
    number(cfg["random_revision"], 0, 1)
    number(cfg["critical_damage_rate"], 1, 10)
    number(cfg["critical_ref_param_down"], 0, 1000)
    require(
        not od["no_stock"]
        and not od["per_hit_taken"]
        and all(len(od[k]) == 5 and len(set(od[k])) == 1 for k in ("per_hit", "per_status"))
        and all(
            len(cfg["over_drive_" + k + "_level5"]) == 5
            for k in ("bonus_turn", "recovery_sp", "damage_up_rate")
        )
        and cfg["sp_recovery_per_turn"] == 2
        and cfg["sp_max"] == 20,
        "未支持的 SP 或 OD 规则",
    )
    require(
        defines["MORALE_MAX_LEVEL"] == 10 and defines["MORALE_REF_PARAM_UP"] == 5,
        "未覆盖的士气规则",
    )
    for k in ("per_hit", "per_status"):
        integer(od[k][0], "OD 回收", 0, 10000)
    for k in ("bonus_turn", "recovery_sp", "damage_up_rate"):
        for n in cfg["over_drive_" + k + "_level5"]:
            integer(n, "OD 参数", int(k == "bonus_turn"), 100000 if k == "damage_up_rate" else 100)
    return resists, b["rbl"][0] + shift


def marks(kits, defines):
    """A matching style is not itself a source of a permanent mark."""
    result = {}
    sources = {kit.member.mark for kit in kits.values() if kit.member.mark}
    for a, kit in kits.items():
        attrs = sources.intersection(kit.member.card["elements"])
        require(len(attrs) <= 1, "不能叠加多种印记")
        attr = next(iter(attrs), None)
        n = sum(attr in k.member.card["elements"] for k in kits.values()) if attr else 0
        result[a] = dict(
            level=n,
            attack=defines["FIRE_MARK_ATTACK_UP"] / 10000 if n else 0,
            defense=defines["FIRE_MARK_DEFENCE_UP"] / 10000 if n >= 2 else 0,
            dr=defines["FIRE_MARK_DAMAGE_RATE_UP"] / 10000 if n >= 3 else 0,
            rate=defines["FIRE_MARK_CRITICAL_RATE_UP"] / 100 if n >= 4 else 0,
            critical=defines["FIRE_MARK_CRITICAL_DAMAGE_UP"] / 10000 if n >= 5 else 0,
            sp=defines["FIRE_MARK_HEAL_SP"] if n == 6 else 0,
        )
    return result


def recipients(scope, actor, target, front, all_actors):
    if scope == "Self":
        return (actor,)
    if scope in ("AllySingle", "AllySingleWithoutSelf"):
        return (target,)
    if scope == "AllySub":
        return tuple(a for a in all_actors if a not in front)
    party = front if scope in ("AllyFront", "AllyFrontWithoutSelf") else all_actors
    if scope in ("AllyFrontWithoutSelf", "AllyAllWithoutSelf"):
        return tuple(a for a in party if a != actor)
    return party


class Battle:
    def __init__(self, fight, rule, raw, config, defines, kits, exceed, save):
        self.fight, self.rule, self.kits = fight, rule, kits
        self.actors = tuple(kits)
        self.exceed = exceed
        self.config, self.defines = config, defines
        self.cfg = config["asset"]
        self.resists, self.border = rules(fight, rule, raw, config, defines)
        self.pattern = responses(raw)
        self.gauge = {}
        if exceed:
            require(
                defines["ELEMENT_GAUGE_UP_VALUE_ON_BATTLE_START"] == 1500
                and defines["ELEMENT_GAUGE_UP_VALUE_SKILL"] == 400
                and defines["ELEMENT_GAUGE_FULL_OVER_DRIVE_POINT_UP"] == 10000
                and defines["ELEMENT_GAUGE_UP_RATE_ADDITIONAL_TURN"] == 10000,
                "未支持的超越来源或回收",
            )
        for k in (
            "MAX_ATTACK_UP",
            "MAX_DAMAGE_RATE_UP",
            "FULL_CRITICAL_DAMAGE_UP",
            "MAX_BUFF_UP",
            "MAX_DEBUFF_UP",
        ):
            self.gauge[k] = defines["ELEMENT_GAUGE_" + k] / 10000 if exceed else 0
        self.marks = marks(kits, defines)
        self.guard = max(
            (m.member.guard for m in kits.values() if self.resists.get(m.member.gauge, 0) < 0),
            default=0,
        )
        reduced = {m.member.gauge for m in kits.values() if m.member.reduction and m.member.gauge}
        self.reduction = {
            a: int(bool(reduced.intersection(k.member.card["elements"]))) for a, k in kits.items()
        }
        self.trained = {a: save["styles"][a].get("orb_complete") is not False for a in kits}
        self.actions = self.cfg["over_drive_bonus_turn_level5"]
        self.refill = self.cfg["over_drive_recovery_sp_level5"]
        od = fight["battle"]["od"]
        self.points = integer(od["per_hit"][0], "有效命中回收")
        self.status = integer(od["per_status"][0], "增减益回收")
        self.energy = {}
        for a, kit in kits.items():
            if any(sk.ep or sk.ep_gain for sk in kit.skills.values()):
                card = kit.member.card
                gain = passive_points(card, "OnOverdriveStart", "HealEp")
                cap = passive_points(card, "OnOverdriveStart", "EpLimitOverwrite", "OverDriveEnd")
                require(gain and cap == 20, "未覆盖该风格的 EP 来源")
                self.energy[a] = dict(start=0, cap=10, od=gain, od_cap=cap)
        if exceed and any(sk.command for k in kits.values() for sk in k.skills.values()):
            require(
                defines["ELEMENT_GAUGE_UP_VALUE_ADMIRAL_NORMAL_SKILL"] == 100,
                "指挥行动超越回收改变",
            )
        self.amplify = {}
        for a, kit in kits.items():
            self.amplify[a] = kit.resonance.copy()
            for kind, bonus, *_ in kit.member.bonuses:
                if kind in ("GiveAttackBuffUp", "GiveDefenseDebuffUp"):
                    self.amplify[a][kind] += bonus
        self.damage = Damage(self)
        self.maxdp = {a: k.panel["dp"] for a, k in kits.items()}
        self.armor = {
            a: (1 - self.marks[a]["defense"], 1 - effects(k.item_effects, None)["DefenseUp"])
            for a, k in kits.items()
        }

    def initial(self):
        target = Target(
            self.fight["battle"],
            self.config["constants"],
            self.defines["ELEMENT_GAUGE_FULL_DAMAGE_RATE_LIMIT_UP"] if self.exceed else 0,
        )
        return Position(
            target,
            {a: 2 + kit.panel["sp"] for a, kit in self.kits.items()},
            self.maxdp.copy(),
            dict.fromkeys(self.actors, 0),
            dict.fromkeys(self.actors, ()),
            90 if self.exceed else None,
            dict.fromkeys(self.energy, 0),
        )

    def jewel(self, actor, key):
        ability = self.kits[actor].member.card.get("growth_abi") or {}
        return 5 if self.trained[actor] and ability.get("l") == key else 0

    def start(self, s, front, phase, opening):
        require(s.target.hp > 0, "击杀后不能再行动")
        require(s.turn <= self.fight["calc"]["rtl"][-1], "超过本期 EX 回合上限")
        require(
            len(front) == len(set(front)) == 3 and set(front) <= self.kits.keys(),
            "前排需要三名不同主战",
        )
        require(not set(front).intersection(s.locked), "麻痹角色不能出手")
        require(
            bool(s.pending) == (phase == "extra") and (not s.pending or front == s.front),
            "追加来源或前排不符",
        )
        integer(opening, "OD 开启等级", 0, 5)
        if phase == "natural":
            require(not s.natural and not s.left and not opening, "自然行动重复或 OD 未结束")
        elif phase == "od":
            require(bool(opening) != bool(s.left), "OD 开启时机错误")
            if opening and s.natural:
                require(s.insert >= opening * 10000, "插入 OD 需要前一动含攻击且选招时已经攒足")
        else:
            require(phase == "extra" and not opening, "阶段不符")
        income = {}
        if s.fresh:
            for a in s.front or front:
                income[a] = self.kits[a].member.flash + self.marks[a]["sp"]
            for a in self.actors:
                add_sp(s.sp, a, (2 if s.turn > 1 else 0) + income.get(a, 0))
        s.fresh = False
        s.front = front
        s.natural |= phase == "natural"
        if opening:
            require(s.budget >= opening and s.od >= opening * 10000, "OD 或剩余额度不足")
            s.budget -= opening
            s.od -= opening * 10000
            s.level, s.left = opening, self.actions[opening - 1]
            for a in self.actors:
                s.sp[a] += self.refill[opening - 1]
            for a, ep in self.energy.items():
                add_sp(s.ep, a, ep["od"], ep["od_cap"])
        return income

    def apply(self, s, actor, target, sk, p, recovered, scenario):
        kind = p["skill_type"]
        wis = self.kits[actor].panel["wis"] + 5 * s.morale[actor]
        amp = self.gauge["MAX_DEBUFF_UP" if kind in DEBUFFS else "MAX_BUFF_UP"] * (s.exceed == 100)
        if kind in ("DefenseDown", "AttackUp"):
            amp += self.amplify[actor][
                "GiveDefenseDebuffUp" if kind == "DefenseDown" else "GiveAttackBuffUp"
            ]
        tier = self.jewel(actor, "DebuffUp" if kind in DEBUFFS else "BuffUp")
        if kind in DEBUFFS:
            if kind == "Fragile" and not scenario.fragile:
                return
            s.debuff += (effect(p, sk.rank, wis, amp, tier * scenario.jewels),)
        elif kind == "Zone":
            s.field = (effect(p, sk.rank, wis, 0, 0),)
        else:
            for a in recipients(p["target_type"], actor, target, s.front, self.actors):
                if not match_style(p, self.kits[a].member.card["elements"]):
                    continue
                if kind == "Morale":
                    s.morale[a] = min(10, s.morale[a] + int(p["power"][0]))
                elif kind in HEALS:
                    index = int(p["diff_for_max"] > 0 and wis >= p["diff_for_max"])
                    amount = floor(p["power"][index] * (1 + p["growth"][index] * (sk.rank - 1)))
                    add_sp(s.dp, a, amount, self.maxdp[a])
                    recovered.append(
                        dict(
                            actor=a,
                            amount=amount,
                            cap=self.maxdp[a],
                            reason="按智力档和技能等级回复，不计溢出",
                        )
                    )
                else:
                    if kind == "BuffCharge":
                        s.buff[a] = tuple(x for x in s.buff[a] if x.kind != kind)
                    s.buff[a] += (effect(p, sk.rank, wis, amp, tier * scenario.jewels),)

    def fee(self, actor, sk):
        return 0 if sk.ep else effective_cost(sk.cost, reduction=self.reduction[actor])

    def ready(self, s, actor, sk, phase):
        key = actor, sk.key
        require_ready(s.cooldowns.get(key), sk.key, s.turn, phase)
        require(s.used[key] < sk.uses, "剩余次数不足")
        require(not sk.raw.get("overwrite") or phase != "extra", "不在追加中使用有费用分支的技能")
        if sk.ep:
            require(s.ep[actor] >= sk.cost, "选招时 EP 不足")
        require(s.sp[actor] >= self.fee(actor, sk), "选招时 SP 不足")
        if not sk.command and key not in s.used:
            count = sum(k[0] == actor and not self.kits[actor].skills[k[1]].command for k in s.used)
            require(count < self.kits[actor].member.capacity, "技能格不足")

    def receive(self, s):
        require(s.natural and not s.left and not s.pending, "还有未执行的行动")
        require(s.target.hp > 0, "击杀后不能交给敌人")
        layer = "dp" if s.target.dp else "hp"
        i = s.turn - 1 if s.target.dp else s.broken_turns
        require(i < len(self.pattern.get(layer, [])), "已到已知敌方行动表末尾")
        threat = self.pattern[layer][i]
        s.atk += threat.buff
        harm = {}
        for a in s.front:
            stats = self.kits[a].panel
            protection = tuple(
                1 - e.value
                for e in sorted(
                    (v for v in s.buff[a] if v.kind == "DefenseUp"), key=lambda v: -v.value
                )[:2]
            )
            harm[a] = incoming(
                con=stats["con"],
                spr=stats["spr"],
                morale=s.morale[a],
                single=threat.single,
                enemy_power=threat.power,
                border=self.border - self.guard,
                rate=self.fight["battle"]["al"][0],
                attack_buff=s.atk,
                mitigation=self.armor[a] + protection,
                hit_count=threat.hits,
                roll=1 + self.cfg["random_revision"],
            )
            s.dp[a] -= harm[a]
            require(s.dp[a] > 0, f"T{s.turn} 前排未能保住 DP")
        s.locked = s.front if threat.lock else ()
        if s.target.dp:
            s.target.dp = min(
                s.target.initial_dp, s.target.dp + floor(s.target.initial_dp * threat.shield)
            )
        else:
            require(not threat.shield, "破盾回复机制未知")
            s.broken_turns += 1
        s.turn += 1
        s.fresh, s.natural, s.insert = True, False, 0
        s.debuff = tick(s.debuff, "EnemyTurnEnd")
        for a in self.actors:
            s.buff[a] = tick(s.buff[a], "EnemyTurnEnd")
        response = dict(name=threat.name, damage=harm)
        if threat.lock:
            response["status"] = [dict(kind="paralysis", targets="front", turns=threat.lock)]
        return response

    def act(self, s, phase, commands, scenario=Roll()):
        actors = s.pending or s.front
        require(isinstance(commands, dict) and set(commands) == set(actors), "应选招者与行动权不符")
        before = s.sp.copy()
        ep_before = s.ep.copy()
        ready = s.od
        queue = []
        for a in actors:
            move = commands[a]
            keys(move, "skill", "target")
            sk = self.kits[a].skills.get(label(move["skill"]))
            require(sk is not None, "没有可确认的技能来源或效果")
            if sk.target in ("ally", "other"):
                require(
                    isinstance(move.get("target"), str) and move["target"] in self.kits,
                    "缺少有效队友目标",
                )
                require(sk.target == "ally" or move["target"] != a, "不能指定自己")
            else:
                require("target" not in move, "该招不能指定队友")
            self.ready(s, a, sk, phase)
            queue.append((a, sk, move.get("target")))
        # Selection happens before the first refund. Skills without attacks execute first.
        queued = sorted(queue, key=lambda row: bool(row[1].attack))
        costs, ct = {}, {}
        pending = set()
        casts, recovery = [], []
        s.count += 1
        for a, sk, target in queued:
            if s.target.hp <= 0:
                break
            s.used[a, sk.key] += 1
            ct[a, sk.key] = sk.cooldown
            costs[a] = self.fee(a, sk)
            s.sp[a] -= costs[a]
            if sk.ep:
                s.ep[a] -= sk.cost
            if sk.ep_gain:
                add_sp(s.ep, a, sk.ep_gain, self.energy[a]["od_cap" if s.level else "cap"])
            charged = any(x.kind == "BuffCharge" for x in s.buff[a])
            for p in sk.before:
                if p is not sk.charged_heal or charged:
                    self.apply(s, a, target, sk, p, recovery, scenario)
            if sk.attack:
                casts.append(self.damage.hit(s, a, sk, scenario, s.count))
                s.od += self.points * sk.raw["hit_count"]
            s.od += self.status * sk.effect + sk.od
            if s.exceed is not None and s.exceed < 100:
                s.exceed = min(100, s.exceed + (1 if sk.command else 4))
                if s.exceed == 100:
                    s.od += 10000
            if s.target.hp <= 0:
                break
            for p in sk.after:
                self.apply(s, a, target, sk, p, recovery, scenario)
            if sk.extra and phase != "extra":
                pending.update(s.front if sk.extra == "front" else [a])
            if sk.refund:
                r = sk.refund
                group = {
                    "self": [a],
                    "front": s.front,
                    "all": self.actors,
                    "target": [target],
                    "others": [k for k in self.actors if k != a],
                }
                for recipient in group[r["to"]]:
                    add_sp(s.sp, recipient, r["value"], r.get("cap", 20))
        s.insert = ready if casts else 0
        s.od = min(50000, s.od)
        s.pending = tuple(a for a in s.front if a in pending)
        s.left -= int(phase == "od")
        level = s.level
        ep_after = s.ep.copy()
        if not s.left and not s.pending:
            if s.level:
                for a, ep in self.energy.items():
                    s.ep[a] = min(s.ep[a], ep["cap"])
            s.level = 0
        advance_cooldowns(s.cooldowns, phase, actors, ct)
        for a in actors if phase == "extra" else self.actors:
            s.buff[a] = tick(s.buff[a], "PlayerTurnEnd")
        s.field = tick(s.field, "PlayerTurnEnd")
        damage = sum(c["damage"] for c in casts)
        if damage > s.peak:
            s.peak, s.peak_turn = damage, s.turn
        window = dict(
            row=s.count,
            turn=s.turn,
            casts=casts,
            damage=damage,
            dp=s.target.dp,
            hp=s.target.hp,
            dr=round(s.target.dr, 2),
            executed=list(costs),
        )
        return dict(
            turn=s.turn,
            before=before,
            after=s.sp.copy(),
            level=level,
            phase=phase,
            costs=costs,
            od_ready=ready,
            od_end=s.od,
            stock=s.budget,
            exceed=s.exceed,
            recover=recovery,
            window=window,
            ep_before=ep_before,
            ep_after=ep_after,
        )

    def play(self, s, move, scenario=Roll()):
        keys(move, "front actions phase open enemy")
        require(
            type(move["enemy"]) is bool and isinstance(move["front"], list),
            "需要明确前排与敌方行动",
        )
        front = tuple(label(k) for k in move["front"])
        income = self.start(s, front, move["phase"], move["open"])
        rec = self.act(s, move["phase"], move["actions"], scenario)
        enemy = None
        if move["enemy"] and s.target.hp > 0:
            enemy = self.receive(s)
            rec["window"]["dp_after_enemy"] = s.target.dp
        return dict(**rec, income=income, enemy=enemy, dp=s.dp.copy())
