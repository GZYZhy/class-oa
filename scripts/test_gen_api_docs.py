"""API 生成器的快速回归，不启动服务或执行数据库操作。"""
import unittest
from fastapi import Depends, FastAPI
from gen_api_docs import access, api_routes, cell, deps, field_rows, health_route, render_operation


class ApiDocumentationTests(unittest.TestCase):
    def test_table_escaping(self):
        self.assertEqual(cell("A|B\n下一段"), "A&#124;B<br>下一段")

    def test_nested_nullable_array_and_cycle(self):
        schemas = {"Node": {"properties": {"title": {"type": "string", "description": "名称"}, "children": {"type": "array", "items": {"$ref": "#/components/schemas/Node"}}}, "required": ["title"]}}
        rows = field_rows({"anyOf": [{"type": "null"}, {"type": "array", "items": {"$ref": "#/components/schemas/Node"}}]}, schemas)
        self.assertEqual(len(rows), 2)
        self.assertIn("[].title", rows[0])
        self.assertIn("名称", rows[0])

    def test_included_auth_dependencies(self):
        from fastapi import APIRouter
        router = APIRouter(prefix="/nested", dependencies=[Depends(deps.admin_required)])
        @router.get("/item")
        def item():
            return {}
        app = FastAPI()
        app.include_router(router, prefix="/api")
        route = next(api_routes(app))
        self.assertEqual(route.path, "/api/nested/item")
        self.assertEqual(access(route), "管理员")

    def test_cookie_auth_is_not_anonymous(self):
        app = FastAPI()
        @app.get("/cookie", dependencies=[Depends(deps.require_cookie_auth)])
        def item():
            return {}
        self.assertIn("仅浏览器 Cookie", access(next(api_routes(app))))

    def test_paragraphs_and_form_media(self):
        app = FastAPI()
        @app.post("/test")
        def item():
            return {}
        op = {"summary": "测试", "description": "第一段\n\n第二段", "requestBody": {"content": {"application/x-www-form-urlencoded": {"schema": {"type": "string"}}}}, "responses": {"200": {"description": "Successful Response", "content": {"application/json": {"schema": {}}}}}}
        result = "\n".join(render_operation("/test", "post", op, next(api_routes(app)), {}))
        self.assertIn("第一段\n\n第二段", result)
        self.assertIn("application/x-www-form-urlencoded", result)
        self.assertNotIn("（JSON）", result)
        self.assertIn("未声明字段模型", result)

    def test_scan_binary_response_has_no_phantom_json(self):
        from app.api.scan import router
        app = FastAPI()
        app.include_router(router)
        response = app.openapi()["paths"]["/api/scan/enhance"]["post"]["responses"]["200"]
        self.assertEqual(set(response["content"]), {"image/jpeg"})

    def test_health_from_owning_source(self):
        app = FastAPI()
        result = health_route(app)
        self.assertEqual(result["status"], "ok")
        self.assertIn("version", result)
        self.assertEqual(next(api_routes(app)).path, "/api/health")


if __name__ == "__main__":
    unittest.main()
