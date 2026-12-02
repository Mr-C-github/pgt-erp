#!/usr/bin/env python3
"""列出界面数据里缺失 zh_CN 的英文名称。

只做「找出来 + 批量回填」，翻译本身交给 local_ask.py。
用法：
    python3 docs/scripts/i18n_audit.py --list          # 只统计
    python3 docs/scripts/i18n_audit.py --dump out.json # 导出待译英文
    python3 docs/scripts/i18n_audit.py --apply map.json# 回填
"""

import argparse
import json

import psycopg2

DB = dict(dbname="pgt_erp", user="odoo", password="odoo", host="127.0.0.1")

# (表, 名称列, 过滤条件) —— 覆盖菜单、产品/费用类目、销售阶段、团队、计量单位、仓库、工艺
TARGETS = [
    ("ir_ui_menu", "name", "parent_id IS NOT NULL"),
    ("product_template", "name", "active"),
    ("crm_stage", "name", "TRUE"),
    ("crm_team", "name", "TRUE"),
    ("uom_uom", "name", "active"),
    ("stock_warehouse", "name", "TRUE"),
    ("stock_location", "name", "active"),
    ("mrp_routing", "name", "active"),
    ("hr_expense", "name", "TRUE"),
    ("res_currency", "name", "active"),
    ("account_tax", "name", "active"),
    ("crm_lost_reason", "name", "TRUE"),
    ("utm_source", "name", "TRUE"),
    ("utm_medium", "name", "TRUE"),
    ("utm_campaign", "name", "TRUE"),
]


def jsonb_targets(cur):
    """只保留 name 为 jsonb 的表：varchar 的名字无法按语言切换，改它等于改数据。"""
    tables = [t for t, _, _ in TARGETS]
    cur.execute(
        """SELECT table_name FROM information_schema.columns
           WHERE column_name = 'name' AND data_type = 'jsonb'
             AND table_name = ANY(%s)""",
        (tables,),
    )
    valid = {r[0] for r in cur.fetchall()}
    return [t for t in TARGETS if t[0] in valid]


def collect(cur, only_missing=True):
    found = {}
    for table, col, cond in jsonb_targets(cur):
        cur.execute(
            f"""SELECT DISTINCT {col}->>'en_US'
                FROM {table}
                WHERE {cond}
                  AND {col}->>'en_US' IS NOT NULL
                  AND ({col}->>'zh_CN' IS NULL OR {col}->>'zh_CN' = '')
                  AND {col}->>'en_US' ~ '[A-Za-z]'""",
        )
        names = [r[0] for r in cur.fetchall() if r[0]]
        if names:
            found[table] = sorted(set(names))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dump", metavar="PATH")
    ap.add_argument("--apply", metavar="PATH")
    args = ap.parse_args()

    conn = psycopg2.connect(**DB)
    cur = conn.cursor()

    if args.apply:
        mapping = json.load(open(args.apply, encoding="utf-8"))
        total = 0
        for table, col, cond in jsonb_targets(cur):
            for en, zh in mapping.items():
                if not en or not zh or en == zh:
                    continue
                cur.execute(
                    f"""UPDATE {table}
                        SET {col} = jsonb_set({col}, '{{zh_CN}}', to_jsonb(%s::text))
                        WHERE {cond} AND {col}->>'en_US' = %s""",
                    (zh, en),
                )
                total += cur.rowcount
        conn.commit()
        print(f"回填 {total} 个字段值，映射 {len(mapping)} 条")
        return

    found = collect(cur)
    flat = sorted({n for names in found.values() for n in names})
    if args.dump:
        json.dump({t: n for t, n in found.items()}, open(args.dump, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        json.dump(flat, open(args.dump + ".flat.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    print(f"缺失 zh_CN：{len(flat)} 条，分布在 {len(found)} 张表")
    for t, names in sorted(found.items(), key=lambda kv: -len(kv[1]))[:6]:
        print(f"  {t}: {len(names)}")


if __name__ == "__main__":
    main()
