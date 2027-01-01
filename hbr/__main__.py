"""Command-line interface for the local HBR planning toolkit."""

import argparse
import sys
from pathlib import Path

from .account import review_account
from .catalog import Catalog, indexed, prepare
from .files import digest, integer, load, pretty, write
from .panel import estimate
from .render import model_credit
from .replay import replay
from .score import calculator, encounter
from .teams import shortlist, squad_missions
from .view import page

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def parser():
    p = argparse.ArgumentParser(description="本机准备 HBR 排轴数据，检查回合，输出离线站位表。")
    sub = p.add_subparsers(dest="cmd", required=True)

    def command(name, help, *groups):
        q = sub.add_parser(name, help=help, description=help)
        if name in ("check", "solve-ex", "verify-ex"):
            q.add_argument("--model", help="本次排轴的模型名，仅作页面署名")
            q.add_argument("--model-version", help="提案者的模型版本或部署标识，需同时指定 --model")
        if "data" in groups:
            q.add_argument("--data", type=Path, required=True, help="日服 JSON 所在目录")
        if "account" in groups:
            q.add_argument("--account", type=Path, required=True, help="本地库存 JSON")
        if "out" in groups:
            q.add_argument("--out", type=Path, required=True, help="新目录，不覆盖旧稿")
        if "event" in groups:
            q.add_argument("--event", type=int, required=True, help="期数")
            q.add_argument("--at", required=True, help="带时区的时间，如 2026-12-28T12:00+09:00")
            if name not in ("solve-ex", "verify-ex"):
                q.add_argument("--difficulty", type=int, default=40)
        if "mode" in groups:
            q.add_argument("--mode", choices=["normal", "ex"], required=True)
        return q

    from .feedback import add_commands

    add_commands(sub)
    command("demo", "运行虚构队伍示例，无需联网或账号", "out")
    f = command("fetch", "仅此命令会按需下载公共原表，先确认来源条款", "out")
    f.add_argument("--event", type=int, required=True)
    f.add_argument("--missions", action="store_true", help="同时下载部队任务表和恒星战表")
    f.add_argument("--difficulty", type=int, default=40, help="要下载的普通战敌方难度")
    q = command("squad-missions", "核对部队任务、纯队与称号缺口", "data", "account", "event")
    q.add_argument("--team", required=True, help="部队名，以当前任务表为准")
    q.add_argument("--level", type=int, default=3, choices=(1, 2, 3))
    q.add_argument("--styles", nargs=6, help="按六个位置给出主战风格 ID")
    q.add_argument("--turn", type=int, help="如需反推普通战所需伤害，填写结算回合")
    q.add_argument("--rule", default="none", help="当期有效规则中的局部字母，默认 none")
    q.add_argument("--no-break", action="store_true", help="反推时计入我方无人破盾")
    command("check-account", "检查持有存档，核对与示例的差异，输出汇总", "data", "account")
    q = command("workbench", "打开示例、空白表或已有存档的本机副本", "data")
    source = q.add_mutually_exclusive_group(required=True)
    source.add_argument("--starter", action="store_true", help="从完整示例开始")
    source.add_argument("--blank", action="store_true", help="从空白存档开始")
    source.add_argument("--account", type=Path, help="已有存档 JSON")
    q.add_argument("--out", type=Path, required=True, help="项目 local/ 下的新 HTML 文件")
    command("prepare", "生成按期数筛选的本地资料夹", "data", "account", "event", "out")
    command("event", "查看所选时间的挑战规则和敌方参数", "data", "event", "mode")
    q = command("search", "查找风格与技能，支持繁中名称和英文 ID", "data")
    q.add_argument("query")
    q.add_argument("--account", type=Path)
    q = command("detail", "只读查询单个标识符的原始资料", "data")
    q.add_argument("kind", choices=["style", "skill", "gear", "enemy"])
    q.add_argument("id")
    q = command("panel", "按已知养成估算未装备面板", "data", "account")
    q.add_argument("style")
    q.add_argument("--all-nodes", action="store_true", help="把能力树全满当作筹备条件")
    command("teams", "按持有、角色去重、六个位置与权重选队", "data", "account").add_argument(
        "spec", type=Path
    )
    q = command("score", "由最高单动伤害估分，或反求目标所需伤害", "data", "event", "mode")
    q.add_argument("--turn", type=int, required=True)
    q.add_argument("--rule", required=True, help="本半期的 A、B… 或 none")
    q.add_argument("--no-break", action="store_true", help="仅普通，无人破盾")
    choice = q.add_mutually_exclusive_group(required=True)
    choice.add_argument("--target", type=int)
    choice.add_argument("--damage", type=int)
    for verb, desc in [
        ("solve-ex", "按敌方弱点和持有风格选队，并尝试已支持的 EX 模拟"),
        ("verify-ex", "只读 EX 动作提案，重新配表、复算资源与伤害"),
    ]:
        q = command(verb, desc, "data", "account", "event", "out")
        q.add_argument("--rule", help="本半期挑战字母，默认全能力规则中加分最高者")
        q.add_argument("--target", type=int, help="默认取 EX 非循环最高奖励")
        if verb == "solve-ex":
            q.add_argument(
                "--teams-only", action="store_true",
                help="只找六人候选和单动伤害门槛，不做战斗模拟",
            )
            q.add_argument(
                "--optimize",
                action="store_true",
                help="冲分。达到目标后继续搜索，在有限候选中比较最低模拟分",
            )
            q.add_argument("--strategy", choices=("auto", "general"), default="auto",
                           help="默认优先兼容旧提案。general 只用通用模拟")
            q.add_argument("--element", choices=("Fire", "Ice", "Thunder", "Light", "Dark"),
                           help="通用模拟指定主战属性，搭配 --mixed 时指定攻击方向")
            q.add_argument("--mixed", action="store_true", help="只搜混编，不启用超越")
            q.add_argument("--width", type=int, default=36, help="蓄力阶段每轮保留的候选数，1–256")
        else:
            q.add_argument("proposal", type=Path)
    q = command("check", "核对个人方案并导出资源账、六站位页面", "data", "account", "out")
    q.add_argument("plan", type=Path)
    q = command("compare", "与同一方案的一处实际读数对照，供 AI 修订")
    q.add_argument("ledger", type=Path)
    q.add_argument("observations", type=Path)
    return p


def compare(ledger, observations):
    if not isinstance(observations, list) or not observations:
        raise ValueError("需要非空观测列表")
    rows = ledger["history"]
    order = {"od_ready": 0, "before": 1, "ep_before": 2, "after": 3, "ep_after": 4, "od_end": 5}
    entries = []
    for o in observations:
        n = integer(o["row"], "行号", 1, len(rows))
        field = o["field"]
        if field not in order or field not in rows[n - 1]:
            raise ValueError("请核对 SP、EP 或 OD 读数的字段和账本")
        person = o.get("actor")
        value = rows[n - 1][field]
        if field in ("before", "after", "ep_before", "ep_after"):
            if not person:
                raise ValueError("需要指定角色键")
            value = value[person]
        elif person is not None:
            raise ValueError("OD 为全队资源")
        observed = integer(o["actual"], "真机读数")
        entries.append(
            {
                "row": n,
                "field": field,
                "actor": person,
                "planned": value,
                "observed": observed,
                "difference": observed - value,
            }
        )
    entries.sort(key=lambda x: (x["row"], order[x["field"]]))
    return {
        "first_difference": next((e for e in entries if e["difference"]), None),
        "checked": len(entries),
        "entries": entries,
        "note": "仅覆盖已提交读数。差值不能独立证明原因。",
    }


def export(plan, account, out, catalog=None, *, credit=""):
    result = replay(plan, account, catalog)
    result["fingerprint"] = {
        "plan": digest(pretty(plan).encode()),
        "account": digest(pretty(account).encode()),
        "tables": catalog.hashes.copy() if catalog else {},
    }
    html = page(plan, result, catalog, credit=credit)
    if out.exists():
        raise ValueError("请选择未使用的输出目录")
    out.mkdir(mode=0o700, parents=True)
    write(out / "ledger.json", pretty(result))
    write(out / "axis.html", html)
    return {
        "page": str(out / "axis.html"),
        "ledger": str(out / "ledger.json"),
        "windows": len(result["history"]),
        "score": result["score"],
        "warnings": result["warnings"],
    }


def run(a):
    if a.cmd in ("feedback", "check-feedback"):
        from .feedback import check_feedback, feedback

        return feedback(a) if a.cmd == "feedback" else check_feedback(a)
    if a.cmd == "demo":
        return export(load(EXAMPLES / "plan.json"), load(EXAMPLES / "demo-account.json"), a.out)
    if a.cmd == "fetch":
        from .fetch import fetch

        return fetch(
            integer(a.event, "期数", 1, 99999), a.out, missions=a.missions,
            difficulty=integer(a.difficulty, "普通难度", 1, 999),
        )
    if a.cmd == "check-account":
        from .workbench import check_account

        return check_account(a.data, a.account)
    if a.cmd == "workbench":
        from .workbench import workbench

        source = EXAMPLES / "account.json" if a.starter else a.account
        return workbench(a.data, source, a.out)
    if a.cmd == "compare":
        return compare(load(a.ledger), load(a.observations))
    credit = model_credit(getattr(a, "model", None), getattr(a, "model_version", None))
    catalog = Catalog(a.data)
    account = load(a.account) if getattr(a, "account", None) else None
    if a.cmd in ("solve-ex", "verify-ex"):
        from .ex import run_ex

        return run_ex(a, catalog, account, credit=credit)
    if a.cmd == "check":
        return export(load(a.plan), account, a.out, catalog, credit=credit)
    if a.cmd == "search":
        return catalog.search(a.query, account)
    if a.cmd == "detail":
        if a.kind == "enemy":
            enemy = catalog.read(a.id)
            if "pattern" not in enemy or enemy.get("label") != a.id:
                raise ValueError("敌方标识不匹配")
            return enemy
        return {
            "style": catalog.styles,
            "skill": catalog.skills,
            "gear": catalog.gear() if a.kind == "gear" else {},
        }[a.kind][a.id]
    if a.cmd == "squad-missions":
        return squad_missions(
            catalog, account, team=a.team, level=a.level, event=a.event, at=a.at,
            difficulty=a.difficulty, styles=a.styles, turn=a.turn, rule=a.rule, no_break=a.no_break,
        )
    if a.cmd == "teams":
        return shortlist(catalog, account, load(a.spec))
    if a.cmd == "panel":
        review_account(account, catalog.styles)
        return estimate(
            a.style,
            account,
            catalog.styles,
            indexed(catalog.read("characters")),
            all_nodes=a.all_nodes,
        )
    if a.cmd == "prepare":
        return prepare(catalog, account, a.event, a.at, a.difficulty, a.out)
    facts = encounter(catalog.event(a.event), a.mode, a.at, a.difficulty)
    if a.cmd == "event":
        return facts
    score = calculator(facts, a.turn, a.rule, a.no_break)
    return score.threshold(a.target) if a.target is not None else score.evaluate(a.damage)


def main():
    a = parser().parse_args()
    try:
        result = run(a)
        sys.stdout.write(pretty(result))
        if a.cmd == "feedback" and a.include_account and not result["private_bundle"]:
            return 2
        if a.cmd == "check-feedback" and not result["matches"]:
            return 2
        if a.cmd == "solve-ex" and not result["simulated"]:
            if a.teams_only and result["candidate_count"]:
                return 0
            print("未完成 ·", result["note"], result["teams"], file=sys.stderr)
            return 2
        if a.cmd in ("solve-ex", "verify-ex") and not result["meets_target"]:
            return 3
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        print("未完成 ·", str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
