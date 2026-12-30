"""从 DATA_MODEL §3.6 独立读取验收依据，应用运行不依赖文档。"""

import re
from pathlib import Path


def documented_matrix():
    doc = Path(__file__).resolve().parents[2] / "docs" / "DATA_MODEL.md"
    section = doc.read_text("utf-8").split("### 3.6 ", 1)[1].split("约束：", 1)[0]
    roles = {}
    cells = {}
    header_checked = False
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        fields = [part.strip() for part in line.strip("|").split("|")]
        if fields[0] in {"P", "M", "D", "O", "V"}:
            key, code, name, scope = fields
            roles[key] = (code.strip("`"), name, scope, True)
        elif fields[0] == "权限码":
            assert fields[1:-1] == list("PMDOV")
            header_checked = True
        elif fields[0].startswith("`"):
            assert header_checked and list(roles) == list("PMDOV")
            for permission in re.findall(r"`([^`]+)`", fields[0]):
                for role, mark in zip(roles.values(), fields[1:-1], strict=True):
                    assert mark in {"✓", "—"}
                    assert (role[0], permission) not in cells
                    cells[role[0], permission] = mark == "✓"
    assert len(cells) == 130 and sum(cells.values()) == 80
    return set(roles.values()), cells
