from dataclasses import replace
from datetime import date,timedelta
from decimal import Decimal
from pathlib import Path
import json
from sqlalchemy import inspect
from customer_test_support import CustomerTestCase
from ai_test_support import write_config,response_body
from database.db import initialize_database
from database.ad_performance_models import AdPerformance
from domain.products import ProductDraft
from domain.ad_performance import PerformanceDraft,PerformanceError,metrics,validate_analysis
from domain.ai_analysis import AIError
from services.product_service import ProductService
from services.ad_performance_service import AdPerformanceService
from services.ad_performance_ai_service import AdPerformanceAIService
from services.ad_data_source import MetaAdsDataSource

RESULT={"表现诊断":"单日数据不足以判断因果", "优化建议":"点击多咨询少时核对消息路径和素材承诺", "验证计划":"保持受众不变，小规模比较素材并跟踪有效咨询"}

class PerformanceTests(CustomerTestCase):
    def setUp(self):
        super().setUp()
        self.products=ProductService(self.engine,self.sales)
        self.product=self.products.create_product(ProductDraft("女士包"))
        self.ads=AdPerformanceService(self.engine,self.sales)
        self.draft=PerformanceDraft("Bag video",date.today(),"美国",self.product.id,Decimal("100"),10000,200,20,5,Decimal("400"))

    def test_formulas_money_precision_and_zero_denominators(self):
        row=self.ads.create_record(self.draft)
        self.assertEqual(row["metrics"],{"CPC":Decimal('.5'),"CTR":Decimal(2),"咨询成本":Decimal(5),"成交成本":Decimal(20),"ROI":Decimal(300)})
        zero=self.ads.create_record(replace(self.draft,name="zero",spend=Decimal(0),impressions=0,clicks=0,inquiries=0,deals=0,revenue=Decimal(0)))
        self.assertTrue(all(value is None for value in zero["metrics"].values()))
        precision=self.ads.create_record(replace(self.draft,name="precision",spend=Decimal('.01'),revenue=Decimal(0),clicks=3))
        self.assertEqual(precision["spend_minor"],1)
        self.assertEqual(precision["metrics"]["ROI"],Decimal(-100))

    def test_validation_duplicates_and_atomic_edits(self):
        row=self.ads.create_record(self.draft)
        with self.assertRaisesRegex(PerformanceError,"已有记录"):self.ads.create_record(self.draft)
        for changes in ({"spend":"NaN"},{"revenue":"-1"},{"spend":"1.001"},{"clicks":True},{"impressions":-1},{"report_date":date.today()+timedelta(days=1)},{"currency":"XXX"},{"country":" "}):
            with self.assertRaises(PerformanceError):self.ads.create_record(replace(self.draft,**changes))
        self.ads.update_record(row["id"],1,replace(self.draft,clicks=250))
        with self.assertRaises(PerformanceError):self.ads.update_record(row["id"],1,self.draft)
        self.assertEqual(self.ads.get_record(row["id"])["clicks"],250)
        other=self.ads.create_record(replace(self.draft,name="other"))
        with self.assertRaises(PerformanceError):self.ads.update_record(other["id"],1,self.draft)
        self.assertEqual(self.ads.get_record(other["id"])["name"],"other")

    def test_ranking_recomputes_totals_and_separates_currency(self):
        self.ads.create_record(replace(self.draft,report_date=date(2026,1,1),spend=Decimal(100),clicks=100,revenue=Decimal(300)))
        self.ads.create_record(replace(self.draft,report_date=date(2026,1,2),spend=Decimal(900),clicks=50,revenue=Decimal(900)))
        self.ads.create_record(replace(self.draft,currency="EUR",spend=Decimal(1),revenue=Decimal(10000)))
        self.ads.create_record(replace(self.draft,name="free",spend=Decimal(0)))
        rows=self.ads.ranking(date(2026,1,1),date.today(),"USD")
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["metrics"]["ROI"],Decimal(20))
        self.assertEqual(rows[0]["metrics"]["CPC"],Decimal(1000)/150)
        self.assertIsNone(rows[1]["metrics"]["ROI"])
        self.assertEqual(len(self.ads.list_records(date.today(),date.today(),"EUR")),1)
        with self.assertRaises(PerformanceError):self.ads.ranking(date.today(),date(2025,1,1),"USD")

    def test_permissions_at_every_entry(self):
        row=self.ads.create_record(self.draft)
        other=AdPerformanceService(self.engine,replace(self.other,role="admin"))
        self.assertEqual(other.list_records(date.today(),date.today(),"USD"),[])
        for action in (lambda:other.get_record(row["id"]),lambda:other.update_record(row["id"],1,self.draft),lambda:other.delete_record(row["id"]),lambda:other.save_analysis(row["id"],1,RESULT),lambda:other.create_record(self.draft)):
            with self.assertRaises(PerformanceError):action()
        admin=AdPerformanceService(self.engine,self.admin)
        self.assertEqual(len(admin.ranking(date.today(),date.today(),"USD")),1)

    def test_ai_saved_then_invalidated_by_edit_and_deleted_record(self):
        row=self.ads.create_record(self.draft);self.ads.save_analysis(row["id"],1,RESULT)
        self.assertEqual(json.loads(self.ads.get_record(row["id"])["analysis_json"]),RESULT)
        self.ads.update_record(row["id"],1,replace(self.draft,inquiries=30))
        self.assertIsNone(self.ads.get_record(row["id"])["analysis_json"])
        with self.assertRaises(PerformanceError):self.ads.save_analysis(row["id"],1,RESULT)
        self.ads.delete_record(row["id"])
        with self.assertRaises(PerformanceError):self.ads.get_record(row["id"])

    def test_deleted_product_preserves_data_and_allows_correction(self):
        row=self.ads.create_record(self.draft);self.products.delete_product(self.product.id)
        saved=self.ads.get_record(row["id"])
        self.assertIsNone(saved["product_id"]);self.assertEqual(saved["product_name"],"女士包")
        self.ads.update_record(row["id"],1,replace(self.draft,spend=Decimal(90)))
        self.assertEqual(self.ads.get_record(row["id"])["spend_minor"],9000)
        newer=self.products.create_product(ProductDraft("New bag"))
        self.ads.create_record(replace(self.draft,product_id=newer.id))
        self.assertEqual(len(self.ads.ranking(date.today(),date.today(),"USD")),2)

    def test_ai_payload_schema_and_reserved_api(self):
        row=self.ads.create_record(self.draft);config=Path(self.temp.name)/"ai.ini";write_config(config,response_format="json_object")
        ai=AdPerformanceAIService(config);body=json.loads(ai.prepare_request(row).body)
        payload=json.loads(body["messages"][1]["content"])
        self.assertEqual(payload["spend"],"100");self.assertEqual(payload["metrics"]["ROI"],"300")
        self.assertNotIn("owner_id",payload)
        self.assertEqual(ai.parse_response(200,response_body(RESULT)),RESULT)
        for content in ('{}','[]',json.dumps({**RESULT,"优化建议":[]}),'{"表现诊断":"a","表现诊断":"b"}'):
            with self.assertRaises(AIError):validate_analysis(content)
        with self.assertRaises(NotImplementedError):MetaAdsDataSource().fetch_records(date.today(),date.today())

    def test_upgrade_and_restart_preserve_existing_product(self):
        AdPerformance.__table__.drop(self.engine)
        for _ in range(2):
            engine=initialize_database(self.path)
            try:
                self.assertIn("ad_performance_records",inspect(engine).get_table_names())
                self.assertEqual(ProductService(engine,self.sales).get_product(self.product.id),self.product)
            finally:engine.dispose()
        row=self.ads.create_record(self.draft)
        engine=initialize_database(self.path)
        try:self.assertEqual(AdPerformanceService(engine,self.sales).get_record(row["id"]),row)
        finally:engine.dispose()
