"""命令行入口：crawl / search / import / stats / export。"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time

from . import config, magnet
from .pipeline import Pipeline
from .storage import Storage, TYPE_FILTERS


def _human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f}{unit}" if unit != "B" else f"{n}B"
        n /= 1024
    return f"{n:.1f}PB"


def cmd_crawl(args) -> int:
    pipe = Pipeline(db_path=config.DB_PATH)
    pipe.start()
    print(f"爬虫已启动（端口 {pipe.stats.get('listen_port', '?')}），Ctrl+C 停止。")
    if args.duration > 0:
        deadline = time.time() + args.duration
        while time.time() < deadline and not pipe.stop.is_set():
            time.sleep(3)
        pipe.stop_and_join()
        print("到达指定时长，已停止。")
    else:
        try:
            while True:
                time.sleep(3)
        except KeyboardInterrupt:
            pipe.stop_and_join()
            print("\n已停止。")
    s = pipe.stats
    print(f"摘要: 收包 {s['recv']} | 发包 {s['sent']} | infohash {s['infohashes']}"
          f" | 元数据成功 {s['meta_ok']} / 失败 {s['meta_fail']}")
    return 0


def cmd_search(args) -> int:
    st = Storage(config.DB_PATH)
    rows, total = st.search(args.query, types=args.type, min_size=args.min_size,
                            order=args.order, limit=args.limit)
    if args.json:
        print(json.dumps({"total": total, "items": [dict(r) for r in rows]},
                         ensure_ascii=False, indent=2))
        return 0
    print(f"共 {total} 条结果（显示前 {len(rows)} 条）\n")
    for r in rows:
        name = r["name"] or "(未获取元数据)"
        size = _human(r["total_size"]) if r["total_size"] else "-"
        print(f"  {r['infohash'][:12]}  {size:>10}  {name[:60]}")
    return 0


def cmd_import(args) -> int:
    st = Storage(config.DB_PATH)
    ok = bad = 0
    with open(args.file, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            m = magnet.parse(line)
            if m and m["infohash"]:
                st.upsert_magnet(m["infohash"], m["dn"], m["xl"])
                ok += 1
            else:
                bad += 1
    print(f"导入完成：有效 {ok} 条，无效 {bad} 条。")
    return 0


def cmd_stats(args) -> int:
    st = Storage(config.DB_PATH)
    print("数据库:", st.counts())
    if config.STATS_PATH.exists():
        print("爬虫:", config.STATS_PATH.read_text(encoding="utf-8"))
    return 0


def cmd_health(args) -> int:
    from . import health, headless
    from .sources import SOURCES

    source_ok = False
    print("== 内置搜索源 ==")
    for s in SOURCES:
        _, ok, status, detail = health.probe_source(s)
        source_ok = source_ok or ok
        print(f"  [{status}] {s.name}({s.id}) — {detail}")
    print("== 候选站点监控 ==")
    for name, url in health.EXTRA_CANDIDATES:
        _, ok, status, detail = health.probe_extra(name, url)
        print(f"  [{status}] {name} — {detail}")
    ok, msg = headless.is_available()
    cfg = config.load()
    headless_flag = "开" if cfg.get("use_headless") else "关"
    print(f"== 无头浏览器: {headless_flag} | {'✅ ' + msg if ok else '❌ ' + msg} ==")
    headless_required = bool(cfg.get("use_headless"))
    return 0 if source_ok and (ok or not headless_required) else 1


def cmd_export(args) -> int:
    st = Storage(config.DB_PATH)
    rows, _ = st.search(args.query or "", types=args.type, limit=args.limit)
    if args.format == "json":
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump([dict(r) for r in rows], f, ensure_ascii=False, indent=2)
    else:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["infohash", "name", "total_size", "file_count", "ext",
                        "source", "discovered_at", "magnet"])
            for r in rows:
                w.writerow([r["infohash"], r["name"], r["total_size"],
                            r["file_count"], r["ext"], r["source"],
                            r["discovered_at"],
                            magnet.build(r["infohash"], r["name"])])
    print(f"已导出 {len(rows)} 条 → {args.out}")
    return 0


def main(argv=None) -> int:
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="magent", description="磁力链接搜索引擎（仅索引元数据）")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crawl", help="启动 DHT 爬虫与元数据抓取")
    c.add_argument("--duration", type=int, default=0, help="运行秒数，0=一直运行")
    c.set_defaults(fn=cmd_crawl)
    s = sub.add_parser("search", help="搜索本地索引")
    s.add_argument("query", nargs="?", default="", help="关键词或 infohash")
    s.add_argument("--type", action="append", choices=list(TYPE_FILTERS), help="类型过滤，可多次")
    s.add_argument("--min-size", dest="min_size", type=int, default=0, help="最小字节数")
    s.add_argument("--order", choices=["time", "size", "name", "seeders", "added", "rank"],
                   default="time")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_search)
    i = sub.add_parser("import", help="从文本文件批量导入磁力链接")
    i.add_argument("file")
    i.set_defaults(fn=cmd_import)
    sub.add_parser("stats", help="查看库与爬虫统计").set_defaults(fn=cmd_stats)
    sub.add_parser("health", help="源健康检查").set_defaults(fn=cmd_health)
    e = sub.add_parser("export", help="导出结果为 CSV/JSON")
    e.add_argument("--out", required=True)
    e.add_argument("--format", choices=["csv", "json"], default="csv")
    e.add_argument("--query", default="")
    e.add_argument("--type", action="append")
    e.add_argument("--limit", type=int, default=100000)
    e.set_defaults(fn=cmd_export)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
