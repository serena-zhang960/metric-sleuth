"""命令行入口：uv run python -m metric_sleuth.datagen

流程：参考数据 → 参数 → 场景 → 商品 → 因子（期望值）→ 流量抽样 → 订单/明细/用户（逐天）→ 写库 → 校验 → 运行清单。
默认使用 data/scenarios/ 下的全部场景；运行清单写到 data/generated/manifest.json。
"""

import argparse
import json
import subprocess
import time
from collections.abc import Mapping
from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime
from pathlib import Path

import numpy as np

from metric_sleuth.config import ROOT_DIR
from metric_sleuth.datagen.factors import Expectation, build_expectation, daily_promotions
from metric_sleuth.datagen.orders import OrderGenerator
from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.products import generate_products
from metric_sleuth.datagen.reference import category_rows, channel_rows, province_rows
from metric_sleuth.datagen.rows import (CategoryRow, ChannelRow, OrderItemRow, OrderRow, ProductRow,
                                        ProvinceRow, TrafficRow, UserRow)
from metric_sleuth.datagen.scenario import Scenario, check_in_range, load_scenarios
from metric_sleuth.datagen.traffic import TrafficSample, sample_traffic, traffic_rows
from metric_sleuth.datagen.verify import run_checks, summary
from metric_sleuth.datagen.writer import ShopWriter
from metric_sleuth.db import get_seed_engine

SCENARIO_DIR = ROOT_DIR / "data" / "scenarios"
OUT_DIR = ROOT_DIR / "data" / "generated"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m metric_sleuth.datagen", description="生成 shop 库的模拟电商数据")
    ap.add_argument("--seed", type=int, default=42, help="随机种子，相同种子 + 相同场景 = 完全相同的数据（默认 42）")
    ap.add_argument("--scenario", type=Path, action="append",
                    help="异常场景 YAML，可重复；不写则使用 data/scenarios/ 下的全部场景")
    ap.add_argument("--no-scenarios", action="store_true", help="不注入任何异常，生成基线数据")
    ap.add_argument("--orders", type=int, help="目标订单数（不含异常时的期望值），默认 500000")
    ap.add_argument("--dry-run", action="store_true", help="只生成、打印统计，不写数据库")
    return ap.parse_args(argv)


def scenario_effects(base: Expectation, exp: Expectation, sample: TrafficSample,
                     scenarios: list[Scenario], days: tuple[date, ...]) -> list[dict]:
    """核对异常是否生效：场景切片内，实际值 / 无异常时的期望值。

    多个场景的切片可能重叠（如 A「华东手机」和 B「抖音」在"华东手机 × 抖音"上重叠），
    所以同时给出"理论比值"（含所有场景的期望 / 无异常期望），实际比值应接近它。
    """
    result = []
    for s in scenarios:
        block = np.ix_(*[np.flatnonzero(m) for m in (s.day_mask(days), *s.filter.masks())])
        base_sessions = float(base.sessions[block].sum())
        base_orders = float((base.sessions * base.cvr)[block].sum())
        exp_sessions = float(exp.sessions[block].sum())
        exp_orders = float((exp.sessions * exp.cvr)[block].sum())
        actual_sessions = int(sample.sessions[block].sum())
        actual_orders = int(sample.orders[block].sum())
        result.append({
            "场景": s.name, "因子": s.factor, "乘数": s.multiplier,
            "会话数：无异常期望": round(base_sessions), "会话数：实际": actual_sessions,
            "会话数：理论比值": round(exp_sessions / base_sessions, 3),
            "会话数：实际比值": round(actual_sessions / base_sessions, 3),
            "订单数：无异常期望": round(base_orders), "订单数：实际": actual_orders,
            "订单数：理论比值": round(exp_orders / base_orders, 3),
            "订单数：实际比值": round(actual_orders / base_orders, 3),
        })
    return result


def _jsonable(obj):
    if is_dataclass(obj):
        return {f.name: _jsonable(getattr(obj, f.name)) for f in fields(obj)}
    if isinstance(obj, Mapping):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    return obj


def _relative(path: Path) -> str:
    """运行清单里记录相对项目根的路径，换台机器也能对上。"""
    try:
        return Path(path).resolve().relative_to(ROOT_DIR).as_posix()
    except ValueError:
        return str(path)


def _git_version() -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT_DIR,
                                capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT_DIR,
                               capture_output=True, text=True).stdout.strip()
        return commit + ("（有未提交改动）" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    t0 = time.perf_counter()

    def log(msg: str) -> None:
        print(f"[{time.perf_counter() - t0:6.1f}s] {msg}", flush=True)

    params = Params()
    if args.orders:
        params = replace(params, traffic=replace(params.traffic, target_orders=args.orders))
    paths = [] if args.no_scenarios else (args.scenario or sorted(SCENARIO_DIR.glob("*.yaml")))
    scenarios = load_scenarios(paths)
    check_in_range(scenarios, params.start, params.end)
    log(f"种子 {args.seed}，场景 {[s.name for s in scenarios] or '无'}，"
        f"日期 {params.start} ~ {params.end}，目标订单约 {params.traffic.target_orders}")

    # 每个环节一个独立的随机数生成器：改动一个环节不会影响其他环节的随机序列
    rng_products, rng_traffic, rng_orders = np.random.default_rng(args.seed).spawn(3)
    products, catalogs = generate_products(params, rng_products)
    base = build_expectation(params)
    exp = build_expectation(params, scenarios)
    sample = sample_traffic(exp, params, rng_traffic)
    effects = scenario_effects(base, exp, sample, scenarios, params.days)
    log(f"商品 {len(products)} 个；流量与订单数抽样完成：会话 {int(sample.sessions.sum())}，订单 {int(sample.orders.sum())}")
    for e in effects:
        log(f"  场景「{e['场景']}」（{e['因子']} × {e['乘数']}）："
            f"会话数 实际/理论 {e['会话数：实际比值']}/{e['会话数：理论比值']}，"
            f"订单数 实际/理论 {e['订单数：实际比值']}/{e['订单数：理论比值']}")

    gen = OrderGenerator(params, exp, sample, catalogs, daily_promotions(params), rng_orders)
    counts: dict[str, int] = {}
    checks, stats = [], {}
    if args.dry_run:
        counts["users"] = len(gen.initial_users())
        for batch in gen.days():
            for key, rows in (("users", batch.users), ("orders", batch.orders), ("order_items", batch.items)):
                counts[key] = counts.get(key, 0) + len(rows)
        counts["daily_traffic"] = int((sample.sessions > 0).sum())
        counts["products"] = len(products)
        log(f"dry-run 完成（未写数据库）：{counts}")
    else:
        with ShopWriter(get_seed_engine()) as w:
            w.clear_all()
            log("已清空 shop 库全部表")
            for cls, rows in ((ProvinceRow, province_rows()), (CategoryRow, category_rows()),
                              (ChannelRow, channel_rows()), (ProductRow, products)):
                w.write(cls, rows)
            w.write(TrafficRow, traffic_rows(sample, params.days))
            log(f"维度表、商品、日流量已写入：{w.counts}")
            w.write(UserRow, gen.initial_users())
            for batch in gen.days():
                w.write(UserRow, batch.users)
                w.write(OrderRow, batch.orders)
                w.write(OrderItemRow, batch.items)
                if batch.day.day == 1:
                    log(f"  写到 {batch.day:%Y-%m}，订单累计 {w.counts.get('orders', 0)}")
            counts = dict(w.counts)
        log(f"写库完成：{counts}")

        engine = get_seed_engine()
        checks = run_checks(engine, params.start, params.end,
                            single_category=params.order.cross_category_prob == 0)
        for c in checks:
            log(f"  {'✅' if c.ok else '❌'} {c.name}" + ("" if c.ok else f"（违规 {c.violations} 行）"))
        stats = summary(engine)
        for k, v in stats.items():
            log(f"  {k}：{v}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "生成时间": datetime.now().isoformat(timespec="seconds"),
        "代码版本": _git_version(),
        "种子": args.seed,
        "dry_run": args.dry_run,
        "场景": [{"文件": _relative(p), **s.model_dump(mode="json")} for p, s in zip(paths, scenarios)],
        "场景效果": effects,
        "各表行数": counts,
        "校验": [{"检查": c.name, "违规行数": c.violations} for c in checks],
        "统计": stats,
        "参数": _jsonable(params),
        "耗时秒": round(time.perf_counter() - t0, 1),
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
                                           encoding="utf-8")
    log(f"运行清单已写入 {OUT_DIR / 'manifest.json'}")
    if any(not c.ok for c in checks):
        raise SystemExit("数据校验未通过，见上方 ❌ 项")


if __name__ == "__main__":
    main()
