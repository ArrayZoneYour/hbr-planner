"""State transitions shared by the turn search and strict EX re-simulation."""

from collections import Counter
from dataclasses import dataclass
from math import floor

from .ex_roles import JOBS, branches, in_element, part, parts, passives, types
from .files import integer
from .mechanics import advance_cooldowns, incoming, require_ready
from .replay import add_sp

ATTACK = {"blast", "execute", "zone", "expose", "shred", "barrage", "focus"}
TARGET = {"dance", "invite", "warm"}
RECOVERY = {"dance": "target", "charge": "self", "barrage": "others"}
EXTRA = {"dance": "self", "eye": "self", "cheer": "front"}
PASSIVE = {"armor", "defend", "master"}
TITLES = dict(recruit="招募", critical="暴击", field="领域", finish="终结", tempo="追加", rush="连发")


@dataclass(frozen=True)
class Threat:
    name: str
    single: bool
    power: float
    hits: int
    lock: int
    buff: float
    shield: float


@dataclass(frozen=True)
class Attack:
    skill: dict
    debuff_at: str | None


def bind_attack(raw, tag, element):
    """Check effect events on the actual attacking branch, not parts array order."""
    skill = raw
    if tag == "execute":
        (skill,) = [s for s in branches(raw) if in_element(s, element)]
    elif tag == "zone":
        paths = branches(raw)
        if len(paths) != 6:
            raise ValueError("未找到满士气的领域分支")
        skill = paths[-1]
    primary, *secondary = skill["parts"]
    count = integer(skill["hit_count"], "技能段数", 1, 98)
    if count != raw["hit_count"] or primary.get("hits") != []:
        raise ValueError("本体段数或时机变化")
    main = skill.get("hits")
    if not isinstance(main, list) or (
        main
        and (
            len(main) != count
            or any(
                not isinstance(h, dict)
                or h.get("type") != "Main"
                or type(h.get("id")) is not int
                or h["id"] != n
                for n, h in enumerate(main, 1)
            )
        )
    ):
        raise ValueError("本体段序不明确")
    expected = {"zone": 5, "focus": 2}.get(tag, 1)
    if len(secondary) != expected:
        raise ValueError("附加效果数量变化")
    # Main/99 is after all of this cast's damage hits. It can affect the
    # second cast of a full-shield double action, never the first one.
    delayed = tag in ("expose", "shred")
    debuff_at = None
    for n, p in enumerate(secondary, 1):
        events = p.get("hits")
        if not isinstance(events, list) or len(events) != 1 or not isinstance(events[0], dict):
            raise ValueError("缺少唯一的附加效果时机")
        event = events[0]
        if (
            event.get("type") != ("Main" if delayed else "Before")
            or type(event.get("id")) is not int
            or event["id"] != (99 if delayed else n)
        ):
            raise ValueError("未覆盖的附加效果时机")
        if p["skill_type"] in ("DefenseDown", "Fragile"):
            debuff_at = event["type"]
        if p["skill_type"] == "Zone" and p.get("elements") != [element]:
            raise ValueError("领域属性不匹配")
    if (tag in ("zone", "execute", "expose", "shred")) != bool(debuff_at):
        raise ValueError("技能的减益结构不匹配")
    return Attack(skill, debuff_at)


def check_attack_up(skill, tag, element):
    p = part(skill, "AttackUp")
    effect = p["effect"]
    if (
        p.get("elements") != ([] if tag == "cheer" else [element])
        or p.get("target_type") != ("AllyFront" if tag == "cheer" else "AllyAll")
        or p.get("target_condition")
        or p.get("cond")
        or effect.get("limitType") != "Only"
        or effect.get("exitCond") != "PlayerTurnEnd"
        or effect.get("exitVal") != [5 if tag == "focus" else 3, 0]
    ):
        raise ValueError("攻击增益的属性、目标、叠加或持续条件变化")


def enemy_actions(raw):
    """The supported prefix must stay on the deterministic shielded pattern."""
    if raw["base_param"]["break_down_turn"] != 0:
        raise ValueError("未覆盖该敌人的破盾倒地规则")
    table = {s["id"]: s for s in raw["skills"]}
    turns = []
    for step in raw["pattern"]["dp"]["p"]:
        if (
            step["condition"]
            or step["is_preemptive"]
            or step["order"] != len(turns) + 1
            or step["weight"] != 100
            or step["target_weight"]
        ):
            break
        strike = None
        bonus = heal = 0
        for key in step["skill_list"]:
            sk = table[key]
            ops = types(sk)
            if ops == ("AttackUp",) and strike is None:
                bonus += sk["parts"][0]["power"][0]
            elif ops == ("HealDpRate",) and strike:
                heal += sk["parts"][0]["power"][0]
            elif ops in (("AttackSkill",), ("AttackSkill", "GrowlDebuff")) and strike is None:
                strike = sk
            else:
                raise ValueError("敌方行动含不支持的效果")
        if strike is None or strike["target_type"] not in ("Single", "All"):
            raise ValueError("缺少可判断目标的敌方攻击")
        p = strike["parts"][0]
        if p["power"][1] != p["power"][0] * 5:
            raise ValueError("敌方攻击曲线变化")
        lock = 0
        if len(strike["parts"]) > 1:
            lock = strike["parts"][1]["effect"]["exitVal"][0]
            if lock != 1 or strike["target_type"] != "All":
                raise ValueError("未支持的异常持续时间或范围")
        single = strike["target_type"] == "Single"
        name = "单体" if single else "全体"
        if lock:
            name += f" {strike['hit_count']} 段轰音，前排下回合麻痹"
        turns.append(Threat(name, single, p["power"][0], strike["hit_count"], lock, bonus, heal))
    return turns


def limit(sk):
    n = sk["use_count"]
    return max(map(abs, n)) if isinstance(n, list) else (999 if n == -1 else n)


def casts(actor, tag):
    """Full-DP rush is selected once but plays the attack twice."""
    return 2 if actor == "rush" and tag in ATTACK else 1


def hits(tag, sk):
    if tag not in ATTACK:
        return 0
    return sk["hit_count"] + (int(part(sk, "Funnel")["power"][0]) if tag == "blast" else 0)


def gives_status(tag):
    # Exclude plain SP recovery, zero-cost command and borrowed pursuit credit.
    return tag not in ("charge", "order")


@dataclass
class State:
    turn: int
    front: tuple
    sp: dict
    dp: dict
    morale: dict
    used: Counter
    cooldowns: dict
    servants: frozenset
    od: int = 0
    budget: int = 9
    gauge: int = 90
    locked: frozenset = frozenset()
    rally: bool = False
    atk: float = 0
    natural: bool = False
    level: int = 0
    left: int = 0
    pending: tuple = ()
    protection: tuple = ()
    special: bool = False

    def copy(self):
        return State(
            **(
                vars(self)
                | dict(
                    sp=self.sp.copy(),
                    dp=self.dp.copy(),
                    morale=self.morale.copy(),
                    used=self.used.copy(),
                    cooldowns=self.cooldowns.copy(),
                )
            )
        )


class Flow:
    def __init__(self, kits, fight, rule, raw, config, element, defines):
        self.kits = kits
        self.fight = fight
        self.rule = rule
        self.element = element
        self.skills = {j: b.profile.skills for j, b in kits.items()}
        self.attacks = {
            (job, tag): bind_attack(raw, tag, element)
            for job, book in self.skills.items()
            for tag, raw in book.items()
            if tag in ATTACK or tag == "special"
        }
        check_attack_up(self.skills["tempo"]["cheer"], "cheer", element)
        check_attack_up(self.attacks["tempo", "focus"].skill, "focus", element)
        for stage in branches(self.skills["critical"]["flare"])[1:]:
            check_attack_up(stage, "flare", element)
        self.enemy = enemy_actions(raw)
        self.config = config
        self.defines = defines
        self.exceed_bonus = {
            k: defines["ELEMENT_GAUGE_" + k] / 10000
            for k in (
                "MAX_ATTACK_UP",
                "MAX_DAMAGE_RATE_UP",
                "FULL_CRITICAL_DAMAGE_UP",
                "MAX_BUFF_UP",
                "MAX_DEBUFF_UP",
            )
        }
        if (
            defines["ELEMENT_GAUGE_UP_VALUE_ON_BATTLE_START"] * len(kits) != 9000
            or defines["ELEMENT_GAUGE_UP_VALUE_SKILL"] != 400
            or defines["ELEMENT_GAUGE_FULL_OVER_DRIVE_POINT_UP"] != 10000
            or defines["MORALE_MAX_LEVEL"] != 10
            or defines["MORALE_REF_PARAM_UP"] != 5
            or defines["FIRE_MARK_HEAL_SP"] != 1
            or element != "Dark"
        ):
            raise ValueError("本战术的超越、印记或士气参数不适用")
        asset = config["asset"]
        self.actions = asset["over_drive_bonus_turn_level5"]
        self.refill = asset["over_drive_recovery_sp_level5"]
        b = fight["battle"]
        if len(b["b"]) != 1 or raw["label"] != b["b"][0] or fight["mode"] != "ex":
            raise ValueError("仅支持单体 EX")
        if b["rdl"] != [0] or b["eg"] or b["bn"][0]["d"][0] <= 0:
            raise ValueError("未覆盖特殊减伤或额外机制")
        r = fight["rules"][rule]
        if r["type"] != "RefParamUp" or r["target"] != "Enemy" or r["parts"] or r["extra"]:
            raise ValueError("仅支持敌方全能力增加")
        self.border = b["rbl"][0] + r["arg"]
        self.rate = b["al"][0]
        od = b["od"]
        if (
            od["no_stock"]
            or od["per_hit_taken"]
            or len(set(od["per_hit"])) != 1
            or len(set(od["per_status"])) != 1
            or len(od["per_hit"]) != 5
            or len(od["per_status"]) != 5
            or asset["sp_max"] != 20
            or asset["sp_recovery_per_turn"] != 2
            or len(self.refill) != 5
            or len(self.actions) != 5
        ):
            raise ValueError("EX 的 OD 或 SP 规则不适用")
        self.point = od["per_hit"][0]
        self.status = od["per_status"][0]
        self.maxdp = {j: b.panel["dp"] for j, b in kits.items()}
        self.flash = {
            j: sum(
                int(p["power"][0])
                for row in passives(b.profile.card, b.profile.lb)
                if row["timing"] == "OnEveryTurn" and row["condition"] == "IsFront()"
                for p in parts(row, "HealSp")
                if p["target_type"] == "Self"
            )
            for j, b in kits.items()
        }
        lead = kits["recruit"].profile
        self.supply = int(lead.power("HealSp"))
        self.rally = int(lead.power("OverDrivePointUp") * 10000)
        self.reduction = int(kits["tempo"].profile.power("ReduceSp"))
        self.border_guard = kits["tempo"].profile.traits["BorderRefPDownByAdmiral"]["dv"]
        if self.actions[-1] != 3 or len(self.enemy) < 1 or not self.rally or not self.supply:
            raise ValueError("所需的 OD、跟班与回槽被动未就绪")
        self.ride_count = int(lead.power("SpecialCommandCountUp"))
        self.ride_hits = self.ride_count * self.skills["recruit"]["special"]["hit_count"]
        self.refunds = {}
        for job, actions in self.skills.items():
            for tag, s in actions.items():
                if tag in RECOVERY:
                    if tag == "barrage":
                        (proc,) = [
                            v
                            for v in kits[job].profile.card["passives"]
                            if "AdditionalHitOnExtraSkill" in types(v)
                        ]
                        p = part(proc, "HealSp")
                        if p["target_type"] != "AllyAllWithoutSelf":
                            raise ValueError("连发的回复对象改变")
                    else:
                        p = part(s, "HealSp")
                    self.refunds[tag] = dict(
                        to=RECOVERY[tag], value=int(p["power"][0]), cap=int(p["value"][0]) or 20
                    )
        self.armor = {}
        for j, book in self.skills.items():
            self.armor[j] = [1 - defines["FIRE_MARK_DEFENCE_UP"] / 10000]
            for tag in PASSIVE & book.keys():
                for p in parts(book[tag], "DefenseUp"):
                    self.armor[j].append(1 - p["power"][0])
            if kits[j].gear["DefenseUp"]:
                self.armor[j].append(1 - kits[j].gear["DefenseUp"])

    def initial(self):
        return State(
            1,
            (),
            {j: 2 + b.panel["sp"] for j, b in self.kits.items()},
            {j: b.initial_dp for j, b in self.kits.items()},
            {j: int(b.resonance["Morale"]) for j, b in self.kits.items()},
            Counter(),
            {},
            frozenset(j for j, b in self.kits.items() if b.profile.power("BIYamawakiServant")),
        )

    def begin(self, state, front):
        previous = state.front or front
        gains = {
            j: self.supply * int(j in state.servants)
            + (1 + self.flash.get(j, 0)) * int(j in previous)
            for j in JOBS
        }
        od = 0
        if not state.rally and len(state.servants) == len(JOBS):
            state.rally = True
            od = self.rally
            state.od = min(50000, state.od + od)
        for j, n in gains.items():
            add_sp(state.sp, j, n + 2 * int(state.turn > 1))
        return dict(sp=gains, od=od, reason="按上回合结束站位结算前卫、跟班和首次全员回槽")

    def fee(self, actor, tag, spirit):
        sk = self.skills[actor][tag]
        price = sk["sp_cost"]
        if tag == "zone":
            if spirit != 10:
                raise ValueError("开领域前需要士气 10")
            if sk.get("overwrite") and sk["overwrite_cond"].endswith("MoraleLevel() >= 6)>0"):
                price = sk["overwrite"]
        return price, max(0, price - self.reduction)

    def play(self, state, front, commands, *, phase="natural", opening=0, special=False):
        """In-place move on an isolated search node. Failed nodes are discarded."""
        integer(opening, "OD 开启等级", 0, 5)
        if (
            type(special) is not bool
            or not isinstance(commands, dict)
            or not isinstance(front, tuple)
        ):
            raise ValueError("动作、站位或特殊指令格式不符")
        if len(front) != 3 or len(set(front)) != 3 or not set(front) <= set(JOBS):
            raise ValueError("前排需要三名不同的出战者")
        if set(front) & state.locked:
            raise ValueError("麻痹角色不能在下一回合出手")
        if bool(state.pending) != (phase == "extra") or state.pending and front != state.front:
            raise ValueError("追加来源或站位变化")
        eligible = state.pending or front
        if set(commands) != set(eligible):
            raise ValueError("选招角色与行动权不符")
        if phase == "natural":
            if state.natural or state.left:
                raise ValueError("重复自然行动或 OD 未结束")
            state.natural = True
        elif phase == "od":
            if bool(opening) == bool(state.left):
                raise ValueError("请核对 OD 开启点")
        elif phase != "extra":
            raise ValueError("未知行动阶段")
        if opening and (phase != "od" or state.od < 10000 * opening or state.budget < opening):
            raise ValueError(f"OD{opening} 不足，现有 {state.od/100:g}%、余 {state.budget} 格")
        if opening:
            state.budget -= opening
            state.od -= 10000 * opening
            state.level = opening
            state.left = self.actions[opening - 1]
            for a in JOBS:
                state.sp[a] += self.refill[opening - 1]
        if special:
            if state.special or phase != "od" or not opening:
                raise ValueError("特殊指令只能在一处开 OD 后使用")
            state.special = True
            state.od = min(50000, state.od + self.ride_hits * self.point)
        ready = state.od
        before = state.sp.copy()
        state.front = front
        fees = {}
        pending = set()
        moves = []
        recovered = []
        selected_ct = {}
        for a in eligible:
            if not isinstance(commands[a], tuple) or len(commands[a]) != 2:
                raise ValueError("技能与目标格式无效")
            tag, target = commands[a]
            if tag not in self.skills[a] or tag in PASSIVE or tag == "special":
                raise ValueError(f"{a} 没有这条主动指令 {tag}")
            if tag in TARGET:
                if target not in JOBS or tag == "dance" and a == target:
                    raise ValueError("选择了无效的队友")
            elif target is not None:
                raise ValueError("该招不能另选队友")
            if tag == "blast" and len(state.servants) != len(JOBS):
                raise ValueError("招募尚未集齐")
            if a == "rush" and tag in ATTACK and state.dp[a] < self.maxdp[a]:
                raise ValueError("DP 低于满值，不能按连发核算")
            if (
                a == "tempo"
                and tag in ("cheer", "focus")
                and self.kits[a].half_dp
                and state.dp[a] * 2 < self.maxdp[a]
            ):
                raise ValueError("支援增幅所需 DP 不足一半")
            sk = self.skills[a][tag]
            base, fee = self.fee(a, tag, state.morale[a])
            if before[a] < fee:
                raise ValueError(f'{a} 的 {sk["label"]} 选招时仅有 {before[a]} SP，需要 {fee}')
            key = (a, tag)
            require_ready(state.cooldowns.get(key), sk["label"], state.turn, phase)
            selected_ct[key] = sk.get("interval_turn", 0)
            state.used[key] += casts(a, tag)
            if state.used[key] > limit(sk):
                raise ValueError(sk["label"] + " 次数不足")
            fees[a] = fee
            moves.append((a, tag, target, base))
            if phase != "extra" and tag in EXTRA:
                pending.update(front if EXTRA[tag] == "front" else [a])
        moves.sort(key=lambda r: r[1] in ATTACK)
        for a, tag, target, _ in moves:
            sk = self.skills[a][tag]
            state.sp[a] -= fees[a]
            if tag in ("dance", "invite"):
                state.servants |= {target}
            if tag in self.refunds:
                gain = self.refunds[tag]
                for b in (
                    [target]
                    if tag == "dance"
                    else [a] if tag == "charge" else [j for j in JOBS if j != a]
                ):
                    add_sp(state.sp, b, gain["value"], gain["cap"])
            if tag in ("wave", "warm", "morale"):
                for b in JOBS if tag == "wave" else [target or a]:
                    state.morale[b] = min(10, state.morale[b] + int(part(sk, "Morale")["power"][0]))
            if tag == "recover":
                heal = part(sk, "ReviveDp")
                if self.kits[a].panel["wis"] < heal["diff_for_max"]:
                    raise ValueError("回复所需智力不足")
                amount = floor(heal["power"][1] * (1 + heal["growth"][1] * (sk["max_level"] - 1)))
                for b in front:
                    recovered.append(
                        dict(
                            actor=b,
                            amount=amount,
                            cap=self.maxdp[b],
                            reason="前卫回复，不能借此突破上限",
                        )
                    )
                    add_sp(state.dp, b, amount, self.maxdp[b])
            if tag in ("recover", "taunt", "guard", "brace"):
                p = part(sk, "DefenseUp")
                value = p["power"][int(self.kits[a].panel["wis"] >= p["diff_for_max"])]
                for b in front if tag == "recover" else (a,):
                    state.protection += ((b, tag, 1 - value),)
            state.od += self.point * hits(tag, sk) + int(gives_status(tag)) * self.status
            if state.gauge < 100:
                state.gauge = min(100, state.gauge + 4)
                if state.gauge == 100:
                    state.od += 10000
        state.od = min(state.od, 50000)
        advance_cooldowns(state.cooldowns, phase, eligible, selected_ct)
        state.pending = tuple(a for a in front if a in pending)
        if phase == "od":
            state.left -= 1
        level = state.level
        if not state.left and not pending:
            state.level = 0
        return dict(
            before=before,
            after=state.sp.copy(),
            costs=fees,
            od_ready=ready,
            od_end=state.od,
            stock=state.budget,
            moves=moves,
            recover=recovered,
            level=level,
            exceed=state.gauge,
            morale=state.morale.copy(),
        )

    def receive(self, state):
        if state.pending or state.left or not state.natural:
            raise ValueError("自然、追加或 OD 行动尚未结束")
        if state.turn > len(self.enemy):
            raise ValueError("敌方行动表不足")
        threat = self.enemy[state.turn - 1]
        state.atk += threat.buff
        state.locked = frozenset(state.front if threat.lock else ())
        taunts = {b for b, t, _ in state.protection if t == "taunt" and b in state.front}
        targets = taunts if threat.single and taunts else state.front
        receipt = {}
        for a in sorted(targets):
            stats = self.kits[a].panel
            skills = sorted(m for b, _, m in state.protection if a == b)[:2]
            damage = incoming(
                con=stats["con"],
                spr=stats["spr"],
                morale=state.morale[a],
                single=threat.single,
                enemy_power=threat.power,
                border=self.border - self.border_guard,
                rate=self.rate,
                attack_buff=state.atk,
                mitigation=self.armor[a] + skills,
                hit_count=threat.hits,
                roll=1 + self.config["asset"]["random_revision"],
            )
            state.dp[a] -= damage
            if state.dp[a] <= 0:
                raise ValueError(f"T{state.turn} {a} 无法保住 DP")
            receipt[a] = damage
        state.turn += 1
        state.protection = ()
        state.natural = False
        return receipt
