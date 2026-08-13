"""
数据中台 - 集成测试
===================
测试各核心模块的基本功能。
"""

import sys
import os
import unittest
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestETLPipeline(unittest.TestCase):
    """测试 ETL Pipeline"""

    def setUp(self):
        self.df = pd.DataFrame({
            "id": [1, 2, 2, 3, 4],
            "name": ["A", "B", "B", "C", "D"],
            "value": [10, 20, 20, 30, 40],
        })

    def test_dedup(self):
        from data_middle_platform.data_ingestion import ETLPipeline
        pipeline = ETLPipeline("test")
        pipeline.add_transform("去重", ETLPipeline.deduplicate(subset=["id"]))
        result, report = pipeline.run(self.df)
        self.assertEqual(len(result), 4)
        self.assertEqual(report.status, "success")

    def test_filter(self):
        from data_middle_platform.data_ingestion import ETLPipeline
        pipeline = ETLPipeline("test")
        pipeline.add_transform("过滤", ETLPipeline.filter_rows(lambda df: df["value"] > 15))
        result, _ = pipeline.run(self.df)
        self.assertEqual(len(result), 4)  # value > 15: [20, 20, 30, 40]


class TestDataWarehouse(unittest.TestCase):
    """测试数据仓库"""

    def setUp(self):
        self.df = pd.DataFrame({"id": [1, 2, 3], "name": ["A", "B", "C"]})

    def test_ingest_and_read(self):
        from data_middle_platform.storage_compute import DataWarehouse
        dw = DataWarehouse("./test_warehouse")
        dw.ingest("ods", "test_table", self.df)
        result = dw.read("ods", "test_table")
        self.assertEqual(len(result), 3)
        self.assertTrue(dw.table_exists("ods", "test_table"))

    def test_promote(self):
        from data_middle_platform.storage_compute import DataWarehouse
        dw = DataWarehouse("./test_warehouse")
        dw.ingest("ods", "promote_test", self.df)
        result = dw.promote("ods", "promote_test")
        self.assertEqual(len(result), 3)
        self.assertTrue(dw.table_exists("dwd", "promote_test"))


class TestComputeEngine(unittest.TestCase):
    """测试计算引擎"""

    def setUp(self):
        self.df = pd.DataFrame({
            "dept": ["A", "A", "B", "B", "C"],
            "salary": [100, 200, 300, 400, 500],
        })

    def test_aggregate(self):
        from data_middle_platform.storage_compute import ComputeEngine
        engine = ComputeEngine()
        result = engine.aggregate(self.df, group_by="dept",
                                  agg_funcs={"salary": "mean"})
        self.assertEqual(len(result), 3)

    def test_quality_check(self):
        from data_middle_platform.storage_compute import ComputeEngine
        engine = ComputeEngine()
        report = engine.quality_check(self.df, rules={"salary": {"min": 0, "max": 1000}})
        self.assertEqual(report["total_rows"], 5)
        self.assertEqual(len(report["violations"]), 0)


class TestDataMasker(unittest.TestCase):
    """测试数据脱敏"""

    def test_mask_phone(self):
        from data_middle_platform.governance_security import DataMasker
        masker = DataMasker()
        masker.add_rule("phone", "mask_phone")
        df = pd.DataFrame({"phone": ["13812345678"]})
        result = masker.mask(df)
        self.assertEqual(result["phone"].iloc[0], "138****5678")

    def test_mask_email(self):
        from data_middle_platform.governance_security import DataMasker
        masker = DataMasker()
        masker.add_rule("email", "mask_email")
        df = pd.DataFrame({"email": ["alice@example.com"]})
        result = masker.mask(df)
        self.assertEqual(result["email"].iloc[0], "a***@example.com")


class TestAccessControl(unittest.TestCase):
    """测试访问控制"""

    def test_permission(self):
        from data_middle_platform.governance_security import AccessController
        ac = AccessController("./test_ac")
        ac.create_user("test_user", roles=["analyst"])
        self.assertTrue(ac.check_permission("test_user", "read"))
        self.assertFalse(ac.check_permission("test_user", "write"))


class TestTokenManager(unittest.TestCase):
    """测试 Token 管理"""

    def test_create_and_verify(self):
        from data_middle_platform.data_service import TokenManager
        tm = TokenManager(secret="test-secret")
        token = tm.create_token("alice", roles=["admin"])
        payload = tm.verify_token(token)
        self.assertEqual(payload["sub"], "alice")
        self.assertIn("admin", payload["roles"])

    def test_revoke(self):
        from data_middle_platform.data_service import TokenManager
        from data_middle_platform.common import AuthenticationError
        tm = TokenManager(secret="test-secret")
        token = tm.create_token("bob")
        tm.revoke_token(token)
        with self.assertRaises(AuthenticationError):
            tm.verify_token(token)


class TestCacheManager(unittest.TestCase):
    """测试缓存管理"""

    def test_set_and_get(self):
        from data_middle_platform.performance import CacheManager
        cache = CacheManager()
        cache.set("key1", "value1")
        self.assertEqual(cache.get("key1"), "value1")

    def test_miss(self):
        from data_middle_platform.performance import CacheManager
        cache = CacheManager()
        self.assertIsNone(cache.get("nonexistent"))

    def test_decorator(self):
        from data_middle_platform.performance import CacheManager
        cache = CacheManager()
        call_count = 0

        @cache.cached(ttl=60)
        def expensive_fn(x):
            nonlocal call_count
            call_count += 1
            return x * 2

        self.assertEqual(expensive_fn(5), 10)
        self.assertEqual(expensive_fn(5), 10)  # 第二次命中缓存
        self.assertEqual(call_count, 1)


class TestWorkflowEngine(unittest.TestCase):
    """测试工作流"""

    def test_full_workflow(self):
        from data_middle_platform.organization import WorkflowEngine
        wf = WorkflowEngine()
        task = wf.create_task("测试任务", "test_type", creator="alice",
                              assignee="bob")
        self.assertEqual(task.status, "waiting_approval")
        wf.approve(task.task_id, approved_by="bob", comment="OK")
        self.assertEqual(task.status, "pending")
        wf.register_handler("test_type", lambda t: {"done": True})
        result = wf.execute(task.task_id)
        self.assertTrue(result["done"])


class TestMetricsCollector(unittest.TestCase):
    """测试指标采集"""

    def test_counter(self):
        from data_middle_platform.performance import MetricsCollector
        mc = MetricsCollector()
        mc.counter("test_total").inc()
        mc.counter("test_total").inc(5)
        self.assertEqual(mc.get_counter("test_total"), 6)

    def test_histogram(self):
        from data_middle_platform.performance import MetricsCollector
        mc = MetricsCollector()
        for v in [0.1, 0.2, 0.3, 0.4, 0.5]:
            mc.histogram("duration").observe(v)
        stats = mc.get_histogram_stats("duration")
        self.assertEqual(stats["count"], 5)
        self.assertAlmostEqual(stats["avg"], 0.3, places=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
