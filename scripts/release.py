"""Local Windows release gate: tests, EXE build, smoke, evidence, clean ZIP."""
import configparser
from datetime import datetime
import hashlib
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import os
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config.version import VERSION
from scripts.prepare_release import prepare_release, RELEASE_DOCS

FILES = ("AI_CRM.exe", "config.ini", *RELEASE_DOCS, "系统测试报告.md")


def create_archive(root=ROOT):
    folder = root / "AI_CRM_release"
    allowed = {*FILES, "SHA256SUMS.txt"}
    if {p.name for p in folder.iterdir()} - allowed:
        raise RuntimeError("Release folder contains unexpected files; refusing to distribute possible user data.")
    for name in FILES:
        if not (folder / name).is_file():
            raise FileNotFoundError(name)
    config = configparser.ConfigParser(interpolation=None)
    config.read(folder / "config.ini", encoding="utf-8-sig")
    if config.get("ai", "api_key", fallback="").strip():
        raise RuntimeError("Release API key must be empty.")
    hashes = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in FILES}
    (folder / "SHA256SUMS.txt").write_text("".join(f"{digest}  {name}\n" for name, digest in hashes.items()), encoding="utf-8")
    archive = root / f"AI_CRM_{VERSION}_Windows_x64.zip"
    temporary = archive.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in (*FILES, "SHA256SUMS.txt"):
            bundle.write(folder / name, f"AI_CRM_release/{name}")
    with zipfile.ZipFile(temporary) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError("ZIP integrity check failed.")
        for name, digest in hashes.items():
            if hashlib.sha256(bundle.read(f"AI_CRM_release/{name}")).hexdigest() != digest:
                raise RuntimeError("ZIP content checksum mismatch.")
    temporary.replace(archive)
    archive.with_suffix(".zip.sha256").write_text(
        f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n", encoding="utf-8")
    return archive


def run_step(name, arguments):
    print(f"Running {name}...", flush=True)
    result = subprocess.run([sys.executable, *arguments], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", errors="replace",
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    output = result.stdout + result.stderr
    log = ROOT / "build" / f"release-{name}.log"
    log.parent.mkdir(exist_ok=True)
    log.write_text(output, encoding="utf-8")
    print("\n".join(output.splitlines()[-7:]), flush=True)
    if result.returncode:
        raise RuntimeError(f"{name} failed; see {log}")
    return output


def main():
    if sys.platform != "win32":
        raise RuntimeError("The Windows EXE release gate must run on Windows.")
    tests = run_step("tests", ["-m", "unittest", "discover", "-s", "tests", "-v"])
    match = re.search(r"Ran (\d+) tests in ([\d.]+)s", tests)
    if not match or not re.search(r"^OK\s*$", tests, re.MULTILINE):
        raise RuntimeError("A complete successful unittest result is required.")
    run_step("build", ["-m", "PyInstaller", "--noconfirm", "--clean", "build_release.spec"])
    prepare_release()
    smoke = run_step("smoke", ["-u", "scripts/smoke_release.py"])
    exe_hash = hashlib.sha256((ROOT / "AI_CRM_release/AI_CRM.exe").read_bytes()).hexdigest()
    from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    import sqlalchemy
    report = f"""# AI Sales CRM v{VERSION} 系统测试与发布报告

验证时间：{datetime.now().astimezone().isoformat(timespec='seconds')}

## 结论与环境

- 回归测试：{match[1]}项全部通过，耗时{match[2]}秒。
- PyInstaller构建成功；实际EXE首次初始化、登录窗口、退出及重启检查通过。
- 环境：{platform.platform()}，{platform.machine()}，Python {platform.python_version()}。
- PyQt {PYQT_VERSION_STR} / Qt {QT_VERSION_STR}，SQLAlchemy {sqlalchemy.__version__}。
- 新增AI Growth Engine；原CRM销售管理回归通过。

## 检查范围

| 检查 | 验证内容 | 结果 |
| --- | --- | --- |
| 登录与权限 | 初始化管理员、密码哈希、错误登录、销售员范围、动态权限、伪造角色 | 通过 |
| 原CRM | 客户CRUD、号码与字段保存、搜索筛选、成交生命周期、Excel导出 | 通过 |
| AI客户分析与回复 | 格式校验、七种英文模板、复制、取消、超时、错误响应 | 本地模拟接口通过 |
| 销售管理 | 24小时/3天/7天提醒、实际成交金额、月份/国家/来源统计 | 通过 |
| 产品与画像 | 产品CRUD、分析保存、历史快照、CRM关联、旧结果失效 | 通过 |
| 广告策略与数据 | 预算和比例校验、保存方案、手工录入、指标计算、分币种排名、优化建议 | 通过 |
| 增长首页 | 四类榜单、营销日报、定时触发、去重、历史、权限隔离 | 通过 |
| AI运营助手 | 四类任务、两段7天ROI对比、跟进跳转、跨日、重试、未知ID拒绝 | 通过 |
| 数据库兼容 | 旧用户/客户结构升级、原字段和密码保留、重复初始化、全部增长模块写入后重启 | 通过 |
| EXE数据库升级 | 实际EXE升级旧结构两次，保留原始记录，integrity_check及foreign_key_check | 通过 |
| 发布路径 | 中文路径、任意工作目录、外置配置、用户数据目录、内置资源路径单元测试 | 通过 |

## 实际EXE检查输出

```text
{smoke.strip()}
```

## 可复现方式

- 完整发布：Windows项目目录运行build.bat。
- 已安装依赖时：.venv\\Scripts\\python.exe scripts\\release.py。
- 回归测试：.venv\\Scripts\\python.exe -m unittest discover -s tests -v。
- 构建日志保存在build/release-tests.log、release-build.log、release-smoke.log，不含真实密钥或客户数据。
- 发布目录提供SHA256SUMS.txt；ZIP提供独立.sha256文件。打包脚本验证ZIP可读取及所有载荷哈希一致。

## 验证边界

- Windows 11 x64完成实际验证；Windows 10 x64为目标平台，本次没有独立Windows 10设备/虚拟机实测。
- 完整登录和页面交互由源码Qt集成测试验证；实际EXE冒烟覆盖初始化/登录窗口及数据库升级，不等同于逐页人工验收。
- AI成功与异常使用本地HTTP模拟服务，未调用真实模型；实际模型可用性、账号额度和网络需部署后确认。
- 自动报告/计划仅在软件运行时触发，不具备关闭软件后的后台任务或离线日期补发功能。
- Meta Ads API仅预留；不自动投放Facebook广告，不自动收发WhatsApp，不提供多电脑数据库同步。
- 本次未进行代码签名或第三方杀毒软件兼容认证；SHA256校验不等同于数字签名。

## 本次EXE校验值

SHA256：`{exe_hash}`
"""
    (ROOT / "docs/系统测试报告.md").write_text(report, encoding="utf-8")
    shutil.copy2(ROOT / "docs/系统测试报告.md", ROOT / "AI_CRM_release/系统测试报告.md")
    archive = create_archive()
    print(f"Release gates passed: {archive}", flush=True)


if __name__ == "__main__":
    main()
