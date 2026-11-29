"""Create a small, deterministic local-marketplace ZIP; never bundle data."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/qingxu-handoff"
sys.path.insert(0, str(PLUGIN / "scripts"))
from sync import safe_path


def build(output):
    output = safe_path(Path(output))
    if not output.is_absolute() or ".." in output.parts or output.exists():
        raise ValueError("输出必须是尚不存在的绝对路径")
    allowed = (ROOT.resolve(), Path("E:/AI_Tools/Codex").resolve())
    if not any(output.resolve().is_relative_to(root) for root in allowed):
        raise ValueError("插件产物只允许写到本项目或Codex工作区")
    names = ("plugin.json", "README.md", "scripts/handoff.py", "scripts/sync.py",
             "skills/qingxu-save/SKILL.md", "skills/qingxu-save/agents/openai.yaml",
             "skills/qingxu-resume/SKILL.md", "skills/qingxu-resume/agents/openai.yaml")
    members = {(PLUGIN / name).relative_to(ROOT).as_posix(): safe_path(PLUGIN / name) for name in names}
    members[".agents/plugins/marketplace.json"] = ROOT / ".agents/plugins/marketplace.json"
    members["LICENSE"] = ROOT / "LICENSE"
    # ZIP 根 README 复用插件 README，不新增维护源，便于解压后直接看到安装说明。
    members["README.md"] = safe_path(PLUGIN / "README.md")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, source in sorted(members.items()):
                info = zipfile.ZipInfo(name, (2026, 11, 29, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, source.read_bytes())
    return {"file": str(output), "bytes": output.stat().st_size,
            "sha256": hashlib.sha256(output.read_bytes()).hexdigest(), "files": sorted(members)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    args = parser.parse_args()
    print(json.dumps(build(args.output), ensure_ascii=True))
