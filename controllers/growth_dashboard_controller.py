"""In-app daily scheduler; never runs while the desktop app is closed."""
import configparser,json
from datetime import datetime
from PyQt6.QtCore import QObject,QTimer
from services.ai_client import AIClient
from services.growth_dashboard_service import GrowthError
from domain.ai_analysis import AIError

class GrowthDashboardController(QObject):
    config_section = "growth"
    default_hour = 18
    report_label = "营销日报"
    def __init__(self,service,ai_service,view):
        super().__init__(view);self.service,self.ai_service,self.view=service,ai_service,view
        self.client=AIClient(ai_service,self);self.pending=None;self.snapshot=None
        config=configparser.ConfigParser(interpolation=None)
        try:
            config.read(ai_service.config_path,encoding="utf-8-sig")
            self.hour=config.getint(self.config_section,"daily_report_hour",fallback=self.default_hour)
            if not 0<=self.hour<=23:self.hour=self.default_hour
            view.auto.setChecked(config.getboolean(self.config_section,"auto_daily_report",fallback=True))
        except (configparser.Error,ValueError):self.hour=self.default_hour
        view.refresh_requested.connect(self.refresh);view.generate_requested.connect(lambda:self.generate(True));view.cancel_requested.connect(self.cancel);view.history_selected.connect(self.show_history)
        self.client.succeeded.connect(self.completed);self.client.failed.connect(self.failed);self.client.finished.connect(lambda:view.set_busy(False))
        self.timer=QTimer(self);self.timer.setInterval(60000);self.timer.timeout.connect(self.tick);self.timer.start()
        self.refresh();view.message.setText(f"本地时间每天{self.hour:02d}:00后，软件运行且AI已配置时自动生成当日{self.report_label}。每账号/日期/币种/权限范围仅一份成功报告。")
        self.start_timer=QTimer(self);self.start_timer.setSingleShot(True);self.start_timer.timeout.connect(self.tick);self.start_timer.start(1500)
    def refresh(self):
        try:
            self.snapshot=self.service.snapshot(self.view.currency.currentText());self.view.show_snapshot(self.snapshot)
            self.view.set_history(self.service.list_reports());self.show_history()
        except Exception:
            self.snapshot=None;self.view.summary.setText("无法读取增长数据，请刷新重试。")
            for table in self.view.tables.values():table.setRowCount(0)
            self.view.set_history([]);self.view.clear_report()
    def tick(self):
        if self.client.running:return
        self.refresh()
        if self.view.auto.isChecked() and datetime.now().hour>=self.hour:self.generate(False)
    def generate(self,manual=False):
        if self.client.running:return
        try:
            snapshot=self.service.snapshot(self.view.currency.currentText())
            prepared=self.ai_service.prepare_request(snapshot)
            claim=self.service.claim(snapshot,json.loads(prepared.body)["model"],retry=manual)
            if claim is None:
                if manual:self.view.message.setText(f"今天此币种已有成功{self.report_label}或任务正在运行；历史列表可查看。")
                self.view.set_history(self.service.list_reports());return
            self.pending=claim;self.view.set_busy(True);self.view.message.setText(f"正在生成{self.report_label}，成功后自动保存历史…")
            self.client.start(prepared)
        except Exception as exc:
            self.failed(str(exc) if isinstance(exc,(AIError,GrowthError)) else f"{self.report_label}生成失败，请检查配置和数据。")
            self.view.set_busy(False)
    def completed(self,result):
        pending=self.pending
        try:
            self.service.finish(*pending,result);self.pending=None
            self.view.set_history(self.service.list_reports(),pending[0]);self.show_history();self.view.message.setText(f"{self.report_label}已保存。数据为生成时快照，不会随后续录入自动改写。")
        except Exception as exc:self.failed(str(exc) if isinstance(exc,(AIError,GrowthError)) else f"{self.report_label}保存失败。")
    def failed(self,message):
        if self.pending:
            try:self.service.finish(*self.pending)
            except Exception:pass
            self.pending=None
        self.view.message.setText(message)
    def cancel(self):self.client.cancel();self.failed(f"已取消{self.report_label}生成，可手动重试。")
    def shutdown(self):self.timer.stop();self.start_timer.stop();self.cancel()
    def show_history(self):
        self.view.clear_report();report_id=self.view.history.currentData()
        if report_id is None:return
        try:self.view.show_report(self.service.get_report(report_id))
        except Exception:self.view.message.setText(f"无法读取{self.report_label}或权限已变化，请刷新。")
