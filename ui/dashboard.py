"""Authenticated dashboard hosting the customer list view."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QPushButton, QTabWidget, QVBoxLayout, QWidget

from services.auth_service import AuthService, UserInfo
from config.version import EDITION
from ui.customer_list import CustomerListView
from ui.create_user import CreateUserDialog
from ui.sales_overview import SalesOverview
from ui.products import ProductListView
from ui.personas import PersonaView
from ui.ad_strategy import AdStrategyView
from ui.ad_performance import AdPerformanceView
from ui.growth_dashboard import GrowthDashboardView
from ui.operations import OperationsView


class DashboardWindow(QMainWindow):
    def __init__(
        self,
        app_name: str,
        version: str,
        database_path: Path,
        current_user: UserInfo,
        auth_service: AuthService,
        width: int = 1100,
        height: int = 720,
    ) -> None:
        super().__init__()
        self.current_user = current_user
        self.auth_service = auth_service
        self.setWindowTitle(f"{app_name} · v{version}")
        self.resize(width, height)
        self.setMinimumSize(720, 480)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("AI Sales CRM · 销售工作台")
        font = title.font()
        font.setPointSize(24)
        title.setFont(font)
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        layout.addLayout(header)

        self.user_label = QLabel(f"当前用户：{current_user.username} · {current_user.role_label}")
        self.user_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.user_label)
        self.user_label.setToolTip("管理员可管理全部客户；销售员可管理自己创建的客户。")
        self.statusBar().setToolTip(f"数据库位置：{database_path}")
        self.create_user_button = None
        if current_user.role == "admin":
            self.create_user_button = QPushButton("创建用户")
            self.create_user_button.clicked.connect(self.open_create_user)
            header.addWidget(self.create_user_button)
        self.customer_view = CustomerListView()
        self.sales_view = SalesOverview()
        self.pages = QTabWidget()
        self.growth_view = GrowthDashboardView()
        self.pages.addTab(self.growth_view, "增长首页")
        self.operations_view = OperationsView()
        self.pages.addTab(self.operations_view, "每日提醒 · AI运营助手")
        self.pages.addTab(self.sales_view, "销售概览")
        self.pages.addTab(self.customer_view, "客户管理")
        self.product_view = ProductListView()
        self.pages.addTab(self.product_view, "产品管理 · AI Growth")
        self.persona_view = PersonaView()
        self.pages.addTab(self.persona_view, "客户画像分析")
        self.ad_strategy_view = AdStrategyView()
        self.pages.addTab(self.ad_strategy_view, "AI广告策略顾问")
        self.ad_performance_view = AdPerformanceView()
        self.pages.addTab(self.ad_performance_view, "广告数据分析")
        self.ad_ranking_view = AdPerformanceView(ranking=True)
        self.sales_view.tabs.addTab(self.ad_ranking_view, "广告效果排名")
        layout.addWidget(self.pages, 1)
        self.statusBar().showMessage(f"就绪 · {EDITION}")

    def open_create_user(self) -> None:
        CreateUserDialog(self.auth_service, self.current_user, self).exec()
