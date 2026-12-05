"""Exercise the real entry point in a fresh process and temporary data directory."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest


class StartupTests(unittest.TestCase):
    def test_login_to_dashboard_and_restart(self):
        script = textwrap.dedent('''
            from PyQt6.QtCore import QTimer
            from PyQt6.QtWidgets import QApplication
            import main
            import os
            from pathlib import Path
            config_path=Path(os.environ["LOCALAPPDATA"])/"test-config.ini"
            config_path.write_bytes(Path("config/config.example.ini").read_bytes())
            main.application_config_path=lambda: config_path
            from ui.login import LoginDialog
            from ui.dashboard import DashboardWindow
            from domain.customers import CustomerDraft

            seen = []
            failures = []
            def interact():
                try:
                    for widget in QApplication.topLevelWidgets():
                        if not widget.isVisible():
                            continue
                        if isinstance(widget, LoginDialog):
                            if widget.first_run:
                                widget.username_input.setText("integration-admin")
                                widget.password_input.setText("integration-password")
                                widget.confirm_input.setText("integration-password")
                                widget.submit_button.click()
                                assert not widget.first_run
                            widget.username_input.setText("integration-admin")
                            widget.password_input.setText("integration-password")
                            widget.submit_button.click()
                            assert widget.current_user is not None
                            seen.append("login")
                        elif isinstance(widget, DashboardWindow):
                            assert widget.current_user.username == "integration-admin"
                            assert widget.current_user.role == "admin"
                            assert widget.pages.currentWidget() is widget.growth_view
                            assert widget.growth_controller is not None
                            assert widget.operations_controller is not None
                            from config.version import VERSION
                            assert f"v{VERSION}" in widget.windowTitle()
                            controller = widget.customer_controller
                            if widget.customer_view.model.rowCount() == 0:
                                controller.service.create_customer(CustomerDraft("Persistent startup customer"))
                                controller.refresh()
                            assert widget.customer_view.model.rowCount() == 1
                            assert widget.customer_view.model.customers[0].name == "Persistent startup customer"
                            widget.operations_controller.refresh()
                            assert widget.operations_view.tables["customers"].rowCount() == 1
                            assert widget.operations_view.tables["customers"].item(0, 1).text() == "Persistent startup customer"
                            assert widget.sales_controller.refresh()
                            assert widget.sales_view.metric_labels["total"].text() == "1"
                            assert widget.sales_view.month_table.rowCount() == 12
                            widget.sales_view.edit_requested.emit(-1)
                            assert widget.pages.currentWidget() is widget.customer_view
                            assert widget.customer_view.message.text()
                            seen.append("dashboard")
                            widget.close()
                except Exception as exc:
                    failures.append(repr(exc))
                    QApplication.exit(1)

            # QApplication must exist before scheduling the recurring timer.
            original = main.QApplication
            def create_app(args):
                app = original(args)
                timer = QTimer(app)
                timer.timeout.connect(interact)
                timer.start(50)
                app.test_timer = timer
                QTimer.singleShot(12000, lambda: app.exit(2))
                return app
            main.QApplication = create_app
            result = main.main()
            assert result == 0, (result, failures, seen)
            assert not failures, failures
            assert seen == ["login", "dashboard"], seen
        ''')
        with tempfile.TemporaryDirectory() as directory:
            environment = {**os.environ, "LOCALAPPDATA": directory, "QT_QPA_PLATFORM": "offscreen"}
            for _ in range(2):
                result = subprocess.run(
                    [sys.executable, "-c", script],
                    cwd=Path(__file__).resolve().parents[1],
                    env=environment, capture_output=True, text=True, timeout=20,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
