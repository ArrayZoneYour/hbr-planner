"""A proposal contains decisions only. Reconstruct all timing, income and receipts."""

from dataclasses import dataclass

from .ex_flow import ATTACK, PASSIVE, TARGET
from .ex_roles import JOBS
from .files import integer, keys, label


@dataclass(frozen=True)
class Move:
    front: tuple
    commands: dict
    phase: str = "natural"
    opening: int = 0
    special: bool = False
    enemy: bool = False

    def play(self, flow, state):
        return flow.play(
            state,
            self.front,
            self.commands,
            phase=self.phase,
            opening=self.opening,
            special=self.special,
        )

    def export(self, flow):
        actions = {}
        for actor, (tag, target) in self.commands.items():
            actions[actor] = dict(skill=flow.skills[actor][tag]["label"])
            if target:
                actions[actor]["target"] = target
        return dict(
            front=list(self.front),
            actions=actions,
            phase=self.phase,
            open=self.opening,
            special=self.special,
            enemy=self.enemy,
        )


def decode_move(flow, row):
    keys(row, "front actions phase open special enemy")
    if type(row["special"]) is not bool or type(row["enemy"]) is not bool:
        raise ValueError("特殊键与敌方行动必须明示为布尔值")
    front = row["front"]
    if not isinstance(front, list) or len(front) != 3 or any(a not in JOBS for a in front):
        raise ValueError("请按左中右指定三个前排席位")
    if type(row["actions"]) is not dict or set(row["actions"]) - set(front):
        raise ValueError("后排不能选招")
    commands = {}
    for actor, c in row["actions"].items():
        keys(c, "skill", "target")
        name = label(c["skill"])
        possible = [
            k
            for k, v in flow.skills[actor].items()
            if k not in PASSIVE | {"special"} and v["label"] == name
        ]
        if len(possible) != 1:
            raise ValueError("无法绑定当前战术中的主动技能 " + name)
        tag = possible[0]
        if (tag in TARGET) != ("target" in c):
            raise ValueError("核对技能的手选目标 " + name)
        commands[actor] = (tag, c.get("target"))
    return Move(
        tuple(front),
        commands,
        row["phase"],
        integer(row["open"], "OD", 0, 5),
        row["special"],
        row["enemy"],
    )


def simulate(flow, moves):
    if not 1 <= len(moves) <= 100:
        raise ValueError("请提供完整行动序列，最多 100 个窗口")
    state = flow.initial()
    rows = []
    fresh = True
    burst = False
    for idx, op in enumerate(moves, 1):
        turn = state.turn
        try:
            income = flow.begin(state, op.front) if fresh else None
            charged = state.od
            if op.opening and state.natural:
                previous = rows[-1]
                if previous["od_ready"] < 10000 * op.opening:
                    raise ValueError("自然行动后插入 OD，前一个窗口选招时尚未充满所需槽")
                if not any(tag in ATTACK for _, tag, _, _ in previous["moves"]):
                    raise ValueError("自然行动后插入 OD，前一个窗口需要有攻击动作")
            step = op.play(flow, state)
            burst |= op.special or any(tag in ATTACK for _, tag, _, _ in step["moves"])
            if burst and op.enemy:
                raise ValueError("仅支持蓄力后同一自然回合内完成所有进攻")
            harm = flow.receive(state) if op.enemy else {}
            rows.append(
                dict(
                    idx=idx,
                    front=op.front,
                    turn=turn,
                    phase=op.phase,
                    special=op.special,
                    enemy=op.enemy,
                    open=op.opening,
                    servants=tuple(j for j in JOBS if j in state.servants),
                    income=income,
                    charged=charged,
                    harm=harm,
                    dp=state.dp.copy(),
                    **step,
                )
            )
            fresh = op.enemy
        except ValueError as err:
            raise ValueError(f"第 {idx} 动 T{turn} · {err}") from err
    if fresh or not burst or not any(tag in ATTACK for _, tag, _, _ in rows[-1]["moves"]):
        raise ValueError("末行需要实际攻击，不能在敌方行动或蓄力时截断")
    return rows
