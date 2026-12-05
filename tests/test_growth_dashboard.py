from datetime import datetime,date,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import json
from customer_test_support import CustomerTestCase
from ai_test_support import write_config,response_body
from database.db import session_scope,initialize_database
from database.models import User,Customer
from database.growth_report_models import GrowthReport
from database.product_models import utcnow
from domain.products import ProductDraft
from domain.customers import CustomerDraft
from domain.ad_performance import PerformanceDraft
from domain.growth_dashboard import FIELDS,validate_report
from domain.ai_analysis import AIError
from services.product_service import ProductService
from services.persona_service import PersonaService
from domain.personas import PERSONA_FIELDS
from services.ad_performance_service import AdPerformanceService
from services.growth_dashboard_service import GrowthDashboardService,GrowthError
from services.growth_report_ai_service import GrowthReportAIService

REPORT={field:"基于快照的测试报告："+field for field in FIELDS}
class GrowthTests(CustomerTestCase):
    def setUp(self):
        super().setUp();self.growth=GrowthDashboardService(self.engine,self.sales)
        self.products=ProductService(self.engine,self.sales);self.product=self.products.create_product(ProductDraft("Bag"))
        self.ads=AdPerformanceService(self.engine,self.sales)
    def test_combines_product_persona_ad_and_crm_without_summing_revenue(self):
        self.sales_service.create_customer(CustomerDraft("Valuable",status="成交",deal_amount=Decimal(500)))
        self.ads.create_record(PerformanceDraft("A",date.today(),"US",self.product.id,Decimal(100),1000,100,20,3,Decimal(300)))
        self.ads.create_record(PerformanceDraft("B",date.today(),"US",self.product.id,Decimal(10),100,10,1,1,Decimal(200)))
        self.ads.create_record(PerformanceDraft("Euro",date.today(),"US",self.product.id,Decimal(1),100,10,100,10,Decimal(999),currency="EUR"))
        PersonaService(self.engine,self.sales).save_analysis(self.product.id,1,{g:{k:"test" for k in fields} for g,fields in PERSONA_FIELDS.items()},"model")
        snapshot=self.growth.snapshot()
        self.assertEqual(snapshot["popular"][0]["inquiries"],21)
        self.assertTrue(snapshot["popular"][0]["personas"])
        self.assertEqual(snapshot["best_ads"][0]["name"],"A")
        self.assertEqual(snapshot["roi_ranking"][0]["name"],"B")
        self.assertEqual(snapshot["today_ads"]["revenue_minor"],50000)
        self.assertEqual(snapshot["today_crm_deal_amount"],"500")
        self.assertEqual(snapshot["new_customers"],1)
        self.assertEqual(snapshot["valuable_customers"][0]["name"],"Valuable")
    def test_scoping_and_unknown_values(self):
        self.service.create_customer(CustomerDraft("Admin",status="成交",deal_amount=Decimal(100)))
        self.sales_service.create_customer(CustomerDraft("Unknown",status="成交"))
        s=self.growth.snapshot()
        self.assertEqual(s["customer_total"],1);self.assertEqual(s["missing_deal_amount"],1)
        self.assertEqual(s["valuable_customers"],[]);self.assertIsNone(s["today_ads"]["metrics"]["ROI"])
        self.assertEqual(GrowthDashboardService(self.engine,self.other).snapshot()["product_total"],0)
    def test_local_day_boundary(self):
        customer=self.sales_service.create_customer(CustomerDraft("Near midnight"))
        with session_scope(self.engine) as session:session.get(Customer,customer.id).created_time=datetime(2026,9,27,16,30)
        snapshot=self.growth.snapshot(now=datetime(2026,9,28,1,tzinfo=timezone(timedelta(hours=8))))
        self.assertEqual(snapshot["new_customers"],1)
    def test_claim_deduplicates_and_failed_retry_is_explicit(self):
        s=self.growth.snapshot();first=self.growth.claim(s,"model")
        self.assertIsNone(self.growth.claim(s,"model",True))
        self.growth.finish(*first)
        self.assertIsNone(self.growth.claim(s,"model"))
        retry=self.growth.claim(s,"model",True);self.assertEqual(first[0],retry[0]);self.assertNotEqual(first[1],retry[1])
        self.growth.finish(*retry,REPORT)
        self.assertIsNone(self.growth.claim(s,"model",True))
        self.assertEqual(len(self.growth.list_reports()),1)
    def test_expired_lease_and_old_results_rejected(self):
        s=self.growth.snapshot();old=self.growth.claim(s,"model")
        with session_scope(self.engine) as session:session.get(GrowthReport,old[0]).updated_time=utcnow()-timedelta(minutes=6)
        new=self.growth.claim(s,"model")
        with self.assertRaises(GrowthError):self.growth.finish(*old,REPORT)
        self.growth.finish(*new,REPORT)
    def test_history_immutable_snapshot_and_role_isolation(self):
        admin=GrowthDashboardService(self.engine,self.admin);snapshot=admin.snapshot();claim=admin.claim(snapshot,"model");admin.finish(*claim,REPORT)
        with self.assertRaises(GrowthError):self.growth.get_report(claim[0])
        with session_scope(self.engine) as session:session.get(User,self.admin.id).role="sales"
        self.assertEqual(admin.list_reports(),[])
        with self.assertRaises(GrowthError):admin.get_report(claim[0])
        with self.assertRaises(GrowthError):admin.claim(snapshot,"model")
    def test_report_schema_and_ai_omits_customer_names(self):
        self.sales_service.create_customer(CustomerDraft("PRIVATE-NAME",status="成交",deal_amount=Decimal(30)))
        config=Path(self.temp.name)/"ai.ini";write_config(config,response_format="json_object")
        ai=GrowthReportAIService(config);body=json.loads(ai.prepare_request(self.growth.snapshot()).body)
        self.assertNotIn("PRIVATE-NAME",body["messages"][1]["content"])
        self.assertEqual(ai.parse_response(200,response_body(REPORT)),REPORT)
        for bad in ('{}','[]',json.dumps({**REPORT,"问题":[]}),'{"问题":"a","问题":"b"}'):
            with self.assertRaises(AIError):validate_report(bad)
    def test_upgrade_repeated_initialization_and_history_persistence(self):
        GrowthReport.__table__.drop(self.engine)
        for _ in range(2):
            engine=initialize_database(self.path);engine.dispose()
        claim=self.growth.claim(self.growth.snapshot(),"model");self.growth.finish(*claim,REPORT)
        self.products.update_product(self.product.id,1,ProductDraft("Changed"))
        engine=initialize_database(self.path)
        try:
            row=GrowthDashboardService(engine,self.sales).get_report(claim[0])
            self.assertEqual(row["snapshot"]["popular"][0]["name"],"Bag")
            self.assertEqual(row["result"],REPORT)
        finally:engine.dispose()
