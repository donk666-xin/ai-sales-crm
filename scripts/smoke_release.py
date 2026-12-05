"""Windows-only smoke check of the real EXE, isolated from user data."""
import ctypes
import argparse
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
user32 = ctypes.windll.user32
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [CALLBACK, wintypes.LPARAM]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]


def run(exe, env, expected):
    process = subprocess.Popen([str(exe)], cwd=exe.parent.parent, env=env)
    found = []
    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        if title.value.startswith("Release Smoke") or title.value == "Unhandled exception in script":
            found.append((hwnd, title.value))
        return True
    callback = CALLBACK(visit)
    try:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            user32.EnumWindows(callback, 0)
            if found:
                if expected not in found[0][1]:
                    messages = []
                    def child(hwnd, _):
                        buf = ctypes.create_unicode_buffer(10000)
                        user32.GetWindowTextW(hwnd, buf, 10000)
                        messages.append(buf.value)
                        return True
                    user32.EnumChildWindows.argtypes = [wintypes.HWND, CALLBACK, wintypes.LPARAM]
                    user32.EnumChildWindows(found[0][0], CALLBACK(child), 0)
                    print(messages)
                    user32.PostMessageW(found[0][0], 0x0010, 0, 0)
                    process.wait(timeout=15)
                    raise AssertionError(found[0][1])
                print("PASS: EXE window:", found[0][1])
                user32.PostMessageW(found[0][0], 0x0010, 0, 0)
                assert process.wait(timeout=15) == 0
                return
            assert process.poll() is None, "EXE exited before creating login window"
            time.sleep(0.2)
        raise AssertionError("Login window did not appear")
    finally:
        if process.poll() is None:
            subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"), "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait(timeout=15)


parser = argparse.ArgumentParser()
parser.add_argument("--exe", type=Path, default=ROOT / "AI_CRM_release/AI_CRM.exe")
args = parser.parse_args()

with tempfile.TemporaryDirectory(prefix="crm-smoke-") as directory:
    root = Path(directory)
    release = root / "中文发布目录"
    release.mkdir()
    shutil.copy2(args.exe, release / "AI_CRM.exe")
    shutil.copy2(ROOT / "config/config.example.ini", release / "config.ini")
    config = release / "config.ini"
    config.write_text(config.read_text(encoding="utf-8-sig").replace("name = AI Sales CRM", "name = Release Smoke").replace("ai_sales_crm.db", "smoke.db"), encoding="utf-8-sig")
    env = {**os.environ, "LOCALAPPDATA": str(root / "userdata")}
    env.pop("QT_QPA_PLATFORM", None)
    run(release / "AI_CRM.exe", env, "初始化管理员")
    database = root / "userdata" / "AI Sales CRM" / "smoke.db"
    assert database.is_file(), "Database is not in user data directory"
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"users", "customers", "products", "persona_analyses", "persona_customers", "ad_strategy_plans", "ad_performance_records", "growth_daily_reports", "operations_daily_plans"} <= tables, tables
    connection.close()
    sys.path.insert(0, str(ROOT))
    from database.db import initialize_database
    from services.auth_service import AuthService
    engine = initialize_database(database)
    try:
        AuthService(engine).bootstrap_admin("smoke-admin", "Smoke-Test-123")
    finally:
        engine.dispose()
    run(release / "AI_CRM.exe", env, "登录")
    assert not list(release.glob("*.db"))
    print("PASS: external config, Chinese path, arbitrary working directory, database schema/location, clean exit and restart")

    # Let the actual EXE, not the source initializer, migrate a pre-phase-6 database.
    from scripts.release_test_support import create_legacy_database
    legacy = root / "legacy-userdata" / "AI Sales CRM" / "smoke.db"
    original_users, original_customers = create_legacy_database(legacy)
    legacy_env = {**env, "LOCALAPPDATA": str(root / "legacy-userdata")}
    for _ in range(2):
        run(release / "AI_CRM.exe", legacy_env, "登录")
        with sqlite3.connect(legacy) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert not connection.execute("PRAGMA foreign_key_check").fetchall()
            assert connection.execute("SELECT * FROM users").fetchall() == original_users
            migrated = connection.execute("SELECT * FROM customers").fetchall()
            assert [row[:13] for row in migrated] == original_customers
            assert migrated[0][13:] == (None, None), "Historical amounts/dates must not be guessed"
            actual_tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert tables <= actual_tables
        connection.close()
    print("PASS: actual EXE legacy migration repeated twice, original user hashes/customer fields preserved, SQLite integrity/foreign keys")
