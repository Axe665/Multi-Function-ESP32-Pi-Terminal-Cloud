"""边/云两仓共享前端文件的校验和。

两边复制同一套 m3.css、主题/图标库与公共组件。改完一边后跑
`python3 scripts/check_web_sync.py` 重写 `scripts/web-shared.sha256`，
再把共享文件和这份清单拷到另一边；CI 用 `--check` 拦住漏同步。
也可以用 `--other ../Modular-Terminal-Cloud` 直接比对另一仓。
"""
from __future__ import annotations

import hashlib
import pathlib
import sys

BASE = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = pathlib.Path(__file__).resolve().with_name("web-shared.sha256")

FILES = [
    "web/src/styles/m3.css",
    "web/src/main.js",
    "web/src/api.js",
    "web/src/lib/auth.js",
    "web/src/lib/glcore.js",
    "web/src/lib/icons.js",
    "web/src/lib/material.js",
    "web/src/lib/theme.js",
    "web/src/components/AdminAuthCard.vue",
    "web/src/components/AlertList.vue",
    "web/src/components/BrandMark.vue",
    "web/src/components/ChartBox.vue",
    "web/src/components/EmptyState.vue",
    "web/src/components/Icon.vue",
    "web/src/components/KpiRow.vue",
    "web/src/components/LoginCard.vue",
    "web/src/components/PageLead.vue",
    "web/src/components/Snackbar.vue",
    "web/src/components/StatusBar.vue",
    "web/src/components/useSnack.js",
    "web/src/components/md/MdDialog.vue",
    "web/src/components/md/MdSelect.vue",
    "web/src/components/md/MdSwitch.vue",
    "web/src/components/md/MdTextField.vue",
    "web/src/assets/material-symbols.woff2",
]


def digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> str:
    lines = []
    for rel in FILES:
        path = BASE / rel
        if not path.is_file():
            raise SystemExit(f"共享前端文件不存在：{rel}")
        lines.append(f"{digest(path)}  {rel}")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if "--check" in argv:
        want = build()
        have = MANIFEST.read_text(encoding="utf-8") if MANIFEST.exists() else ""
        if have != want:
            print("web-shared.sha256 和共享前端文件对不上，重跑：python3 scripts/check_web_sync.py",
                  file=sys.stderr)
            return 1
        print(f"共享前端文件一致（{len(FILES)} 个）")
        return 0
    if "--other" in argv:
        i = argv.index("--other")
        other = pathlib.Path(argv[i + 1]).resolve()
        bad = []
        for rel in FILES:
            a, b = BASE / rel, other / rel
            if not b.is_file():
                bad.append(f"缺少 {rel}")
            elif digest(a) != digest(b):
                bad.append(f"不同 {rel}")
        if bad:
            for line in bad:
                print(line, file=sys.stderr)
            return 1
        print(f"与 {other.name} 一致（{len(FILES)} 个共享前端文件）")
        return 0
    MANIFEST.write_text(build(), encoding="utf-8")
    print(f"已写入 {MANIFEST.relative_to(BASE)}（{len(FILES)} 个文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
