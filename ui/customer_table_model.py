"""Qt table presentation model; receives immutable data rather than ORM objects."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt

from domain.customers import CUSTOMER_COLUMNS, CustomerData, display_time


class CustomerTableModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.customers: list[CustomerData] = []

    def set_customers(self, customers: list[CustomerData]) -> None:
        self.beginResetModel()
        self.customers = list(customers)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.customers)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(CUSTOMER_COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.customers):
            return None
        customer = self.customers[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return customer.id
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        field = CUSTOMER_COLUMNS[index.column()][0]
        value = getattr(customer, field)
        if field in ("last_contact_time", "created_time", "closed_time"):
            return display_time(value)
        if value is None:
            return "未填写"
        if field in ("estimated_order_amount", "deal_amount"):
            return f"{value:.2f}"
        return str(value)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return CUSTOMER_COLUMNS[section][1]
        return str(section + 1)
