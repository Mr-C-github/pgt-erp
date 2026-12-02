#!/usr/bin/env python3
"""把 deploy/i18n/zh_CN_menu_overrides.json 写进 ir_ui_menu 的 zh_CN。

新库重建后跑一次即可；只改字典里的键，不动其它翻译。
"""

import json
import pathlib

import psycopg2

ROOT = pathlib.Path(__file__).resolve().parents[2]
MAP_FILE = ROOT / "deploy/i18n/zh_CN_menu_overrides.json"
DB = dict(dbname="pgt_erp", user="odoo", password="odoo", host="127.0.0.1")


def main():
    mapping = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    conn = psycopg2.connect(**DB)
    cur = conn.cursor()
    total = 0
    for en, zh in mapping.items():
        cur.execute(
            """UPDATE ir_ui_menu
               SET name = jsonb_set(name, '{zh_CN}', to_jsonb(%s::text))
               WHERE name->>'en_US' = %s""",
            (zh, en),
        )
        total += cur.rowcount
    conn.commit()
    print(f"更新 {total} 条菜单名，映射 {len(mapping)} 条")


if __name__ == "__main__":
    main()
