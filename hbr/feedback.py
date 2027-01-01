"""Opt-in, local bug reports. Never collect arbitrary arguments, logs or paths."""

import io
import re
import struct
import sys
import zipfile
from pathlib import Path

from .account import review_account
from .fetch import LIMIT, TABLES
from .files import decode, digest, integer, keys, pretty, write
from .portraits import PROJECT
from .score import when
from .workbench import check_snapshot, tables

FORMAT = "hbr-feedback-v1"
MAX_SAVE = 2 * 1024**2
MAX_META = 16 * 1024
CLIENTS = ("cli", "plugin", "browser", "other")
TASKS = (
    "solve-ex", "verify-ex", "workbench", "check-account", "prepare", "check", "compare",
    "squad-missions", "teams", "score", "fetch", "event", "search", "detail", "panel",
    "demo", "other",
)
CORE = """
abilities.py battle.py battle_report.py combat.py combat_effects.py combat_party.py general_ex.py tactics.py
__init__.py __main__.py accessory_options.py account.py axis.css axis.js catalog.py cost.py
ex.py ex_candidates.py ex_damage.py ex_flow.py ex_gear.py ex_report.py ex_roles.py
ex_search.py ex_turns.py feedback.py fetch.py files.py level_growth.py loadout.py
mechanics.py panel.py portraits.py render.py replay.py score.py teams.py view.py workbench.py
""".split()
FILES = ["hbr/" + key for key in CORE] + ["index.html", "workbench.css", "workbench.js"]
DATA = TABLES + ("score_attack", "event", "missions", "dimension_battle")
PROBLEM = (
    ValueError, KeyError, IndexError, AttributeError, TypeError, ArithmeticError, OSError,
    RecursionError,
)
BOUNDS = {
    "event": (1, 99999), "target": (1, 10**14), "difficulty": (1, 999),
    "width": (1, 256), "exit_code": (0, 255), "turn": (1, 999), "damage": (0, 10**14),
}
STATUS = {
    "omitted": "未指定存档",
    "unreadable": "文件缺失、不是普通文件或体积超限",
    "parse": "JSON 无法读取或存在重复字段",
    "schema": "存档结构或数值无效",
    "tables": "本机资料不足或与存档不匹配",
    "valid": "已通过本机存档检查",
}


def add_commands(sub):
    title = "生成本机反馈材料，默认不附存档，不联网"
    q = sub.add_parser("feedback", help=title, description=title, allow_abbrev=False)
    q.add_argument("--out", type=Path, required=True, help="新目录")
    q.add_argument("--data", type=Path, help="问题发生时使用的资料目录")
    q.add_argument("--account", type=Path, help="实际读取的库存，仅用于检查")
    q.add_argument("--include-account", action="store_true", help="另建含完整库存的私下反馈包")
    q.add_argument("--client", choices=CLIENTS, default="other")
    q.add_argument("--task", choices=TASKS, default="other", help="出现问题的操作")
    for field in BOUNDS:
        q.add_argument("--" + field.replace("_", "-"), type=int)
    q.add_argument("--at", help="用于选期的时间，含时区")
    q.add_argument("--mode", choices=("normal", "ex"))
    q.add_argument("--rule", help="一个规则字母或 none")
    q.add_argument("--no-break", action="store_true", default=None)
    q.add_argument("--strategy", choices=("auto","general"))
    q.add_argument("--element", choices=("Fire","Ice","Thunder","Light","Dark"))
    q.add_argument("--mixed", action="store_true", default=None)
    mode = q.add_mutually_exclusive_group()
    mode.add_argument("--optimize", action="store_true")
    mode.add_argument("--teams-only", action="store_true")
    title = "核对私下反馈包与本机版本和资料，不执行包内内容"
    q = sub.add_parser("check-feedback", help=title, description=title, allow_abbrev=False)
    q.add_argument("bundle", type=Path)
    q.add_argument("--data", type=Path, required=True)
    q.add_argument("--out", type=Path, help="版本和表一致时另存核准的 account.json 到新目录")


def settings(values):
    """Filter both sender flags and untrusted reports. No original command line."""
    keys(values, "client task optimize teams_only", "at mode rule no_break strategy element mixed " + " ".join(BOUNDS))
    if "strategy" in values and values["strategy"] not in ("auto","general"):
        raise ValueError("请核对战斗策略")
    if "element" in values and values["element"] not in ("Fire","Ice","Thunder","Light","Dark"):
        raise ValueError("请核对攻击属性")
    if "mixed" in values and type(values["mixed"]) is not bool:
        raise ValueError("混编标记应为布尔值")
    if values["client"] not in CLIENTS or values["task"] not in TASKS:
        raise ValueError("入口或操作未知")
    if not all(type(values[k]) is bool for k in ("optimize", "teams_only")) or (
        values["optimize"] and values["teams_only"]
    ):
        raise ValueError("求解模式无效")
    for key, bounds in BOUNDS.items():
        if key in values:
            integer(values[key], key, *bounds)
    if "no_break" in values and type(values["no_break"]) is not bool:
        raise ValueError("请核对无人破盾条件")
    if "mode" in values and values["mode"] not in ("normal", "ex"):
        raise ValueError("请核对玩法")
    if "rule" in values and not re.fullmatch(r"[A-Z]|none", values["rule"]):
        raise ValueError("请核对规则字母")
    if "at" in values:
        date = values["at"]
        if not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2})?(Z|[+-][0-9]{2}:[0-9]{2})",
            date,
        ):
            raise ValueError("请核对选期时间与时区")
        when(date)
    return values


def read(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("需要大小合适的普通文件")
    with path.open("rb") as file:
        raw = file.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("文件过大")
    return raw


def version():
    sources = {}
    for key in FILES:
        raw = read(PROJECT / key, 1024**2)
        sources[key] = digest(raw.replace(b"\r\n", b"\n"))
    return digest(pretty(sources).encode())


def data_version(data, account=None):
    result = {}
    if data is not None and not data.is_symlink():
        for key in DATA:
            path = data / (key + ".json")
            try:
                if path.exists() or path.is_symlink():
                    if account is not None and account.exists() and path.samefile(account):
                        result[key] = None
                    else:
                        result[key] = digest(read(path, LIMIT))
            except PROBLEM:
                result[key] = None
    return result


def check_save(account, data, hashes):
    def checked(path):
        raw = read(path, LIMIT)
        if digest(raw) != hashes[path.stem]:
            raise ValueError("资料表发生变化")
        return decode(raw)

    if not hashes.get("styles") or None in hashes.values():
        raise ValueError("请核对本机资料表")
    if data is None or data.is_symlink() or not data.is_dir():
        raise ValueError("需要原始本机资料")
    return check_snapshot(account, tables(data, reader=checked))


def standard(account):
    review_account(account)
    for rows in account.get("equipment", {}).values():
        for row in rows:
            for key in ("rolls", "options"):
                if key in row and not isinstance(row[key], list):
                    raise ValueError("装备词条和开孔需要数组")
    raw = pretty(account).encode()
    if len(raw) > MAX_SAVE:
        raise ValueError("存档过大")
    return raw


def inventory(path, data, hashes):
    if path is None:
        return "omitted", None
    stage = "unreadable"
    try:
        raw = read(path, MAX_SAVE)
        stage = "parse"
        account = decode(raw)
        stage = "schema"
        normalized = standard(account)
        stage = "tables"
        check_save(account, data, hashes)
        return "valid", normalized
    except PROBLEM:
        return stage, None


def bundle(report, raw):
    """Fixed filenames and timestamps. The archive is not encrypted."""
    payload = dict(report, account_sha256=digest(raw))
    info = pretty(payload).encode()
    if len(info) > MAX_META:
        raise ValueError("反馈信息过长")
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as z:
        for name, content in (("report.json", info), ("account.json", raw)):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            z.writestr(entry, content)
    return result.getvalue()


def feedback(args):
    if args.include_account and (not args.account or not args.data):
        raise ValueError("附存档时请指定实际使用的 --account 和 --data")
    fields = ["client", "task", "optimize", "teams_only", "at", "mode", "rule", "no_break", "strategy", "element", "mixed", *BOUNDS]
    context = settings({k: getattr(args, k) for k in fields if getattr(args, k, None) is not None})
    hashes = data_version(args.data, args.account)
    state, raw = inventory(args.account, args.data, hashes)
    os_name = sys.platform if sys.platform in ("darwin", "linux", "win32") else "other"
    report = dict(
        format=FORMAT, code=version(), platform=os_name,
        python=".".join(map(str, sys.version_info[:3])),
        inputs=context, tables=hashes, inventory=state,
    )
    issue = (
        "## 怎样复现\n\n"
        "- 我做了什么（插件请注明名称与版本）\n"
        "- 期望的结果\n"
        "- 实际结果或第一处差异（请删去个人信息）\n\n"
        f"## 本机核对\n\n入口 `{args.client}`，操作 `{args.task}`。{STATUS[state]}。"
        "参数由反馈人填写，未重跑任务。\n\n"
        "<details>\n<summary>复现参数、工具版本和资料摘要</summary>\n\n"
        "```json\n" + pretty(report) + "```\n\n</details>\n"
    )
    packed = bundle(report, raw) if args.include_account and raw is not None else None
    args.out.mkdir(mode=0o700, parents=True)
    write(args.out / "issue.md", issue)
    if packed is not None:
        write(args.out / "private.zip", packed)
    return {
        "public_report": "issue.md", "inventory": state,
        "private_bundle": "private.zip" if packed else None,
        "note": STATUS[state] + "。先检查 issue.md，填写经过再贴到 Issue。"
        + ("private.zip 含完整持有，未加密。仅按本人意愿私下提供。" if packed else "未附存档。")
        + "没有上传任何文件。",
    }


def unpack(data):
    """Only accept an unmodified two-file, stored archive. Never extract paths."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.namelist() != ["report.json", "account.json"]:
            raise ValueError("包内容有误")
        for entry, limit in zip(z.infolist(), (MAX_META, MAX_SAVE)):
            if (
                entry.compress_type != zipfile.ZIP_STORED or entry.flag_bits
                or entry.file_size != entry.compress_size or entry.file_size > limit
            ):
                raise ValueError("反馈包格式有误")
        report = decode(z.read("report.json"))
        account = decode(z.read("account.json"))
    raw = standard(account)
    keys(report, "format code platform python inputs tables inventory account_sha256")
    if (
        report.pop("account_sha256") != digest(raw)
        or report["format"] != FORMAT or report["inventory"] != "valid"
        or report["platform"] not in ("win32", "darwin", "linux", "other")
        or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", report["python"])
        or not re.fullmatch(r"[0-9a-f]{64}", report["code"])
    ):
        raise ValueError("清单无效")
    supplied = report["tables"]
    if not isinstance(supplied, dict) or "styles" not in supplied or any(
        k not in DATA or not re.fullmatch(r"[a-f0-9]{64}", v)
        for k, v in supplied.items()
    ):
        raise ValueError("资料摘要无效")
    settings(report["inputs"])
    if bundle(report, raw) != data:
        raise ValueError("包内容被修改")
    return report, account, raw


def check_feedback(args):
    try:
        data = read(args.bundle, MAX_META + MAX_SAVE + 1024)
        report, account, raw = unpack(data)
    except PROBLEM + (zipfile.BadZipFile, struct.error, RuntimeError, EOFError) as exc:
        raise ValueError("反馈包无效，请提供原样生成的 private.zip") from exc
    current = data_version(args.data)
    submitted = report["tables"]
    changed = [
        k for k in DATA
        if k in current or k in submitted
        if not current.get(k) or current[k] != submitted.get(k)
    ]
    code_matches = report["code"] == version()
    summary = None
    if code_matches and not changed:
        try:
            summary = check_save(account, args.data, current)
        except PROBLEM as exc:
            raise ValueError("包内存档未通过本机核对，请核对资料与存档版本") from exc
        if args.out is not None:
            args.out.mkdir(mode=0o700, parents=True)
            write(args.out / "account.json", raw)
    return dict(
        matches=summary is not None, code_matches=code_matches, different_tables=changed,
        inputs=report["inputs"], platform=report["platform"], python=report["python"],
        matches_example=summary["matches_example"] if summary else None,
        saved="account.json" if args.out is not None and summary else None,
        note=(
            "所列工具、资料与存档检查通过。仍要比对原始操作与实际现象。"
            if summary else "请先对齐工具和列出的资料版本，再用原参数复查。未保存存档。"
        ),
    )
