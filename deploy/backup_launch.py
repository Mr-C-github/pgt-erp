#!/usr/bin/env python3
"""备份任务的 launchd 入口。

为什么不让 launchd 直接跑 /bin/sh deploy/backup.sh：
    macOS 的 TCC 不给以 /bin/sh 为可执行文件的 launchd 任务访问 ~/Documents，
    日志里只有一句 `Operation not permitted`，退出码 126；而产物目录里还有
    上次手动跑出来的归档——只看文件时间会误判成「备份正常」。
    2026-12-03 在同一台机器上实测：
        /bin/sh          → ls ~/Documents/odoo 被拒
        odoo-venv/python → 可以读，且它 subprocess 起的 /bin/sh 也可以读
    所以入口用「位于 ~/Documents 内的 python」，再由它调用 backup.sh。
    这是本机开发环境的绕法；Linux 服务器没有 TCC，cron 直接跑 backup.sh 即可。
"""

import os
import subprocess
import sys

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backup.sh")

if not os.path.exists(SCRIPT):
    print("找不到 backup.sh：%s" % SCRIPT)
    sys.exit(2)

sys.exit(subprocess.call(["/bin/sh", SCRIPT]))
