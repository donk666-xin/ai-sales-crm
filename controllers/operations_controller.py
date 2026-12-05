"""Reuse the cancellable daily scheduler with an independent plan store."""
from controllers.growth_dashboard_controller import GrowthDashboardController


class OperationsController(GrowthDashboardController):
    config_section = "operations"
    default_hour = 9
    report_label = "运营计划"
