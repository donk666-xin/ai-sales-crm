"""Refresh sales dashboards and handle explicitly recorded customer contacts."""

import logging

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from services.customer_service import CustomerError


class SalesController(QObject):
    customers_changed = pyqtSignal()

    def __init__(self, service, view):
        super().__init__(view)
        self.service, self.view = service, view
        view.refresh_requested.connect(self.refresh)
        view.contact_requested.connect(self.record_contact)
        self.timer = QTimer(self)
        self.timer.setInterval(60_000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def refresh(self):
        try:
            self.view.show_snapshot(self.service.snapshot(self.view.year_input.value()))
            return True
        except CustomerError as exc:
            self.view.show_error(str(exc))
        except Exception as exc:
            logging.getLogger(__name__).error("Sales dashboard failed (%s)", type(exc).__name__)
            self.view.show_error("无法读取销售统计，请检查数据库后重试。")
        return False

    def record_contact(self, customer_id):
        try:
            self.service.customers.record_contact(customer_id)
            self.customers_changed.emit()
            if self.refresh():
                self.view.message.setText("已记录当前联系时间，提醒已更新。")
        except CustomerError as exc:
            self.refresh()
            self.view.message.setText(str(exc))
        except Exception:
            self.view.message.setText("记录联系时间失败，请稍后重试。")
