"""AI Sales CRM desktop entry point."""

from __future__ import annotations

import configparser
import logging
import os
from pathlib import Path
import sys

from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from database.db import initialize_database
from config.settings import application_config_path, application_data_directory
from config.version import VERSION
from controllers.customer_controller import CustomerController
from controllers.sales_controller import SalesController
from services.auth_service import AuthService
from services.ai_service import AIService
from services.customer_service import CustomerService
from services.sales_service import SalesService
from services.product_service import ProductService
from services.product_ai_service import ProductAIService
from controllers.product_controller import ProductController
from controllers.persona_controller import PersonaController
from services.persona_service import PersonaService
from services.persona_ai_service import PersonaAIService
from services.ad_strategy_service import AdStrategyService
from services.ad_strategy_ai_service import AdStrategyAIService
from controllers.ad_strategy_controller import AdStrategyController
from controllers.ad_performance_controller import AdPerformanceController, AdRankingController
from services.ad_performance_service import AdPerformanceService
from services.ad_performance_ai_service import AdPerformanceAIService
from services.growth_dashboard_service import GrowthDashboardService
from services.growth_report_ai_service import GrowthReportAIService
from controllers.growth_dashboard_controller import GrowthDashboardController
from services.operations_service import OperationsService
from services.operations_ai_service import OperationsAIService
from controllers.operations_controller import OperationsController
from ui.dashboard import DashboardWindow
from ui.login import LoginDialog


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    app = QApplication(sys.argv)
    app.setApplicationName("AI Sales CRM")
    app.setOrganizationName("AI Sales CRM")

    engine = None
    try:
        config = configparser.ConfigParser(interpolation=None)
        config_path = application_config_path()
        try:
            with config_path.open(encoding="utf-8-sig") as config_file:
                config.read_file(config_file)
        except (configparser.Error, UnicodeError):
            raise ValueError("config.ini 格式不正确，请检查配置文件。") from None

        filename = config.get("database", "filename")
        if not filename or Path(filename).name != filename or filename in {".", ".."}:
            raise ValueError("数据库 filename 必须是不含目录的文件名。")
        database_path = application_data_directory() / filename
        engine = initialize_database(database_path)

        auth_service = AuthService(engine)
        login = LoginDialog(config.get("app", "name"), auth_service, first_run=not auth_service.has_users())
        if login.exec() != QDialog.DialogCode.Accepted:
            return 0
        if login.current_user is None:
            return 1

        window = DashboardWindow(
            app_name=config.get("app", "name"),
            version=VERSION,
            database_path=database_path,
            current_user=login.current_user,
            auth_service=auth_service,
            width=config.getint("window", "width"),
            height=config.getint("window", "height"),
        )
        customer_service = CustomerService(engine, login.current_user)
        window.customer_controller = CustomerController(customer_service, window.customer_view, AIService(config_path))
        window.sales_controller = SalesController(SalesService(customer_service), window.sales_view)
        window.product_controller = ProductController(ProductService(engine, login.current_user), ProductAIService(config_path), window.product_view)
        window.persona_controller = PersonaController(PersonaService(engine, login.current_user), window.product_controller.service, customer_service, PersonaAIService(config_path), window.persona_view)
        window.pages.currentChanged.connect(lambda _: window.persona_controller.refresh() if window.pages.currentWidget() is window.persona_view else None)
        app.aboutToQuit.connect(window.persona_controller.client.cancel)
        window.ad_strategy_controller = AdStrategyController(AdStrategyService(engine, login.current_user), window.product_controller.service, AdStrategyAIService(config_path), window.ad_strategy_view)
        window.pages.currentChanged.connect(lambda _: window.ad_strategy_controller.on_show() if window.pages.currentWidget() is window.ad_strategy_view else None)
        app.aboutToQuit.connect(window.ad_strategy_controller.client.cancel)
        ad_data = AdPerformanceService(engine, login.current_user)
        window.ad_performance_controller = AdPerformanceController(ad_data, window.product_controller.service, AdPerformanceAIService(config_path), window.ad_performance_view)
        window.ad_ranking_controller = AdRankingController(ad_data, window.ad_ranking_view)
        window.ad_performance_controller.changed.connect(window.ad_ranking_controller.refresh)
        window.sales_view.refresh_requested.connect(window.ad_ranking_controller.refresh)
        app.aboutToQuit.connect(window.ad_ranking_controller.timer.stop)
        window.growth_controller = GrowthDashboardController(GrowthDashboardService(engine, login.current_user), GrowthReportAIService(config_path), window.growth_view)
        window.customer_controller.customers_changed.connect(window.growth_controller.refresh)
        window.ad_performance_controller.changed.connect(window.growth_controller.refresh)
        window.pages.currentChanged.connect(lambda _: window.growth_controller.refresh() if window.pages.currentWidget() is window.growth_view else None)
        app.aboutToQuit.connect(window.growth_controller.shutdown)
        window.pages.currentChanged.connect(lambda _: window.ad_performance_controller.refresh() if window.pages.currentWidget() is window.ad_performance_view else None)
        window.customer_controller.customers_changed.connect(window.sales_controller.refresh)
        window.sales_controller.customers_changed.connect(window.customer_controller.refresh)
        def edit_from_overview(customer_id):
            window.pages.setCurrentWidget(window.customer_view)
            window.customer_controller.edit_customer_id(customer_id)

        window.sales_view.edit_requested.connect(edit_from_overview)
        window.operations_controller = OperationsController(OperationsService(engine, login.current_user), OperationsAIService(config_path), window.operations_view)
        window.operations_view.edit_requested.connect(edit_from_overview)
        window.customer_controller.customers_changed.connect(window.operations_controller.refresh)
        window.ad_performance_controller.changed.connect(window.operations_controller.refresh)
        window.pages.currentChanged.connect(lambda _: window.operations_controller.refresh() if window.pages.currentWidget() is window.operations_view else None)
        app.aboutToQuit.connect(window.operations_controller.shutdown)
        window.pages.currentChanged.connect(lambda _: window.sales_controller.refresh() if window.pages.currentWidget() is window.sales_view else None)
        app.aboutToQuit.connect(window.sales_controller.timer.stop)
        def add_first_product():
            window.pages.setCurrentWidget(window.product_view)
            window.product_controller.add()

        window.persona_view.product_create_requested.connect(add_first_product)
        window.ad_strategy_view.product_create_requested.connect(add_first_product)
        window.product_controller.products_changed.connect(window.persona_controller.refresh)
        window.product_controller.products_changed.connect(window.ad_strategy_controller.on_show)
        window.product_controller.products_changed.connect(window.growth_controller.refresh)
        window.product_controller.products_changed.connect(window.operations_controller.refresh)
        window.pages.currentChanged.connect(lambda _: window.product_controller.refresh() if window.pages.currentWidget() is window.product_view else None)
        window.show()
        return app.exec()
    except Exception as exc:
        logging.exception("Application startup failed")
        QMessageBox.critical(None, "启动失败", f"AI Sales CRM 无法启动：\n{exc}")
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
