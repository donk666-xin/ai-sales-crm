from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
from uuid import uuid4
from customer_test_support import CustomerTestCase
from ai_test_support import write_config,response_body
from database.db import initialize_database
from database.ad_strategy_models import AdStrategyPlan
from domain.products import ProductDraft
from domain.ad_strategy import StrategyInput,budget_to_minor,validate_strategy,render_report
from domain.ai_analysis import AIError
from services.product_service import ProductService
from services.ad_strategy_service import AdStrategyService,StrategyError
from services.ad_strategy_ai_service import AdStrategyAIService

RESULT={"广告目标":"Messages","目标理由":"先验证咨询需求", "素材比例":{"视频":70,"图片":30,"轮播":0},"素材建议":"视频展示使用场景，图片展示已知细节", "测试方案":{"预算分":10000,"周期天数":7,"测试变量":"仅比较素材形式", "执行步骤":"同一市场和受众比较素材", "评估与停止条件":"记录有效咨询，达到总预算停止"},"假设与限制":"尚无转化数据，先小规模测试"}
INPUTS=StrategyInput("美国","C端零售客户",10000,"USD")

class StrategyTests(CustomerTestCase):
    def setUp(self):
        super().setUp()
        self.products=ProductService(self.engine,self.sales)
        self.product=self.products.create_product(ProductDraft("女士包"))
        self.plans=AdStrategyService(self.engine,self.sales)

    def save(self,token=None):return self.plans.save_plan(self.product.id,1,INPUTS,RESULT,"mock-model",token or str(uuid4()))

    def test_budget_exact_and_input_validation(self):
        self.assertEqual(budget_to_minor("100.01"),10001)
        for bad in ("0","-1","NaN","Infinity","1.001","1000000000"):
            with self.assertRaises(AIError):budget_to_minor(bad)
        for inputs in (replace(INPUTS,market=" "),replace(INPUTS,budget_minor=True),replace(INPUTS,currency="bad"),replace(INPUTS,customer_type="bad")):
            with self.assertRaises(AIError):inputs.validate()

    def test_invalid_ai_allocations_budgets_and_schema(self):
        bads=[]
        for key,value in (("素材比例",{"视频":70,"图片":40,"轮播":0}),("素材比例",{"视频":True,"图片":99,"轮播":0}),("广告目标","Unknown"),("目标理由",[])):
            bad=deepcopy(RESULT);bad[key]=value;bads.append(bad)
        for key,value in (("预算分",10001),("预算分",0),("周期天数",0),("周期天数",91),("预算分",1.5)):
            bad=deepcopy(RESULT);bad["测试方案"][key]=value;bads.append(bad)
        for bad in bads:
            with self.assertRaises(AIError):validate_strategy(json.dumps(bad),INPUTS)
        with self.assertRaises(AIError):validate_strategy('{"广告目标":"Messages","广告目标":"Sales"}')
        with self.assertRaises(AIError):validate_strategy(json.dumps({**RESULT,"extra":"x"}))
        self.assertEqual(validate_strategy(json.dumps(RESULT),INPUTS),RESULT)

    def test_save_reopen_and_idempotency(self):
        token=str(uuid4());first=self.save(token)
        self.assertEqual(self.save(token),first)
        with self.assertRaises(StrategyError):
            self.plans.save_plan(self.product.id,1,replace(INPUTS,market="英国"),RESULT,"mock-model",token)
        second=self.save();self.assertNotEqual(first,second)
        saved=self.plans.get_plan(first)
        self.assertEqual(saved["inputs"]["budget_minor"],10000)
        self.assertEqual(saved["result"],RESULT)
        self.assertIn("USD 100.00",saved["report_text"])
        self.assertIn("视频70%",saved["report_text"])
        engine=initialize_database(self.path)
        try:self.assertEqual(AdStrategyService(engine,self.sales).get_plan(first)["result"],RESULT)
        finally:engine.dispose()

    def test_permissions_and_forged_role(self):
        saved=self.save()
        other=AdStrategyService(self.engine,replace(self.other,role="admin"))
        self.assertEqual(other.list_plans(),[])
        with self.assertRaises(StrategyError):other.get_plan(saved)
        with self.assertRaises(StrategyError):other.save_plan(self.product.id,1,INPUTS,RESULT,"model",str(uuid4()))
        admin=AdStrategyService(self.engine,self.admin)
        created=admin.save_plan(self.product.id,1,INPUTS,RESULT,"model",str(uuid4()))
        self.assertEqual(self.plans.get_plan(created)["owner_id"],self.sales.id)

    def test_edit_delete_history_and_stale_save(self):
        saved=self.save()
        self.products.update_product(self.product.id,1,ProductDraft("changed"))
        with self.assertRaises(StrategyError):self.save()
        self.products.delete_product(self.product.id)
        row=self.plans.get_plan(saved)
        self.assertIsNone(row["product_id"])
        self.assertEqual(row["product_snapshot"]["name"],"女士包")
        with self.assertRaises(StrategyError):self.save()

    def test_ai_payload_only_product_and_explicit_inputs(self):
        config=Path(self.temp.name)/"ai.ini";write_config(config,response_format="json_object")
        ai=AdStrategyAIService(config)
        product=replace(self.product,cost=12,notes="private",image_path="secret/path",target_market="法国")
        prepared=ai.prepare_request(product,INPUTS);body=json.loads(prepared.body)
        self.assertNotIn("private",body["messages"][1]["content"])
        self.assertNotIn("secret/path",body["messages"][1]["content"])
        self.assertEqual(json.loads(body["messages"][1]["content"])["投放输入"]["market"],"美国")
        self.assertEqual(body["response_format"],{"type":"json_object"})
        self.assertEqual(ai.parse_response(200,response_body(RESULT)),RESULT)
        self.assertTrue(prepared.url.endswith("/chat/completions"))
        with self.assertRaises(AIError):ai.parse_response(401,b"secret")

    def test_upgrade_adds_table_preserving_product(self):
        AdStrategyPlan.__table__.drop(self.engine)
        for _ in range(2):
            engine=initialize_database(self.path)
            try:
                self.assertEqual(AdStrategyService(engine,self.sales).list_plans(),[])
                self.assertEqual(ProductService(engine,self.sales).get_product(self.product.id),self.product)
            finally:engine.dispose()
