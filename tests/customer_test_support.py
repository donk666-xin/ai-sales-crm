"""Isolated database fixtures for customer tests; no production accounts touched."""

from pathlib import Path
import tempfile
import unittest

from database.db import initialize_database, session_scope
from database.models import User
from services.auth_service import UserInfo
from services.customer_service import CustomerService


class CustomerTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "crm.db"
        self.engine = initialize_database(self.path)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.engine.dispose)
        actors = []
        with session_scope(self.engine) as session:
            for name, role in (("admin", "admin"), ("sales", "sales"), ("other", "sales")):
                user = User(username=name, password="fixture-not-for-login", role=role)
                session.add(user)
                session.flush()
                actors.append(UserInfo(user.id, name, role))
        self.admin, self.sales, self.other = actors
        self.service = CustomerService(self.engine, self.admin)
        self.sales_service = CustomerService(self.engine, self.sales)
        self.other_service = CustomerService(self.engine, self.other)
