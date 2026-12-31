import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from server import app, analyze

class ImpactTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ",ENGINE_KEY="test")
        env.start()
        self.addCleanup(env.stop)
    def test_direct_and_indirect(self):
        data = analyze("create view a as select * from raw.x; create view b as select * from a; create view c as select 1", "RAW.X")
        self.assertEqual(data["affected"], [["raw.x", "a"], ["raw.x", "a", "b"]])
        self.assertEqual(data["other"], ["c"])

    def test_cte(self):
        graph = analyze("create view sales as with tmp as (select * from raw.payments) select * from tmp", "raw.payments")
        self.assertEqual(graph["nodes"], ["raw.payments", "sales"])

    def test_join_shortest(self):
        result = analyze("create view a as select * from x; create view b as select * from x join a using(id)", "x")
        self.assertEqual(result["affected"], [["x","a"],["x","b"]])

    def test_cycles_terminate(self):
        result = analyze("create view a as select * from b; create view b as select * from a", "a")
        self.assertEqual(result["affected"], [["a","b"]])

    def test_leaf(self):
        self.assertEqual(analyze("create table t as select * from x", "t")["affected"], [])

    def test_invalid(self):
        client = TestClient(app,headers={"X-Engine":"test"})
        for sql in ["", "select 1", "drop table t", "create view v as select * from x; create view v as select * from y", "create view a as select * from z"]:
            with self.subTest(sql=sql):
                self.assertEqual(client.post("/api/analyze", json={"sql":sql, "failed":"x"}).status_code,400)

    def test_api(self):
        response = TestClient(app,headers={"X-Engine":"test"}).post("/api/analyze",json={"sql":"create view x as select * from orders","failed":"orders"})
        self.assertEqual(response.json()["direct"], ["x"])
