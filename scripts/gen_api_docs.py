#!/usr/bin/env python3
"""从路由与 OpenAPI 一次生成 API 分页、目录和搜索索引，不导入 app.main 或连接数据库。"""
import ast
import inspect
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from fastapi import FastAPI  # noqa: E402
from fastapi.routing import APIRoute  # noqa: E402
from app.api import api_router  # noqa: E402
from app.api import deps  # noqa: E402
from app.config import settings  # noqa: E402

CONTENT = ROOT / "frontend/src/help/content"
CATALOG = CONTENT.parent / "catalog.json"
METHODS = ("get", "post", "put", "patch", "delete", "head", "options")


def cell(value):
    """描述可包含表格分隔符和多段落，不能破坏生成的 Markdown 表格。"""
    return str(value).replace("|", "&#124;").replace("\r", "").replace("\n", "<br>")


def resolve(schema, schemas):
    return schemas.get(schema["$ref"].rsplit("/", 1)[-1], {}) if "$ref" in schema else schema


def type_name(schema):
    if not schema:
        return "未声明"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    for union in ("anyOf", "oneOf", "allOf"):
        if union in schema:
            return " / ".join(type_name(s) for s in schema[union])
    kind = schema.get("type", "object" if "properties" in schema else "未声明")
    if kind == "array":
        return type_name(schema.get("items", {})) + "[]"
    return kind + (f" ({schema['format']})" if schema.get("format") else "")


def notes(schema):
    parts = [schema.get("description", "")]
    if "enum" in schema:
        parts.append("可选：" + "、".join(f"`{v}`" for v in schema["enum"]))
    if "default" in schema:
        parts.append("默认：`" + json.dumps(schema["default"], ensure_ascii=False) + "`")
    for key, label in (("minimum", "最小值"), ("maximum", "最大值"), ("exclusiveMinimum", "须大于"), ("exclusiveMaximum", "须小于"), ("minLength", "最短长度"), ("maxLength", "最长长度"), ("minItems", "最少项数"), ("maxItems", "最多项数"), ("pattern", "格式")):
        if key in schema:
            parts.append(f"{label}：`{schema[key]}`")
    return "；".join(p for p in parts if p) or "—"


def field_rows(schema, schemas, prefix="", seen=(), depth=0):
    """展示完整字段路径；截断循环引用，避免同名模型无限展开。"""
    ref = schema.get("$ref")
    if ref in seen or depth > 4:
        return []
    schema = resolve(schema, schemas)
    seen = (*seen, ref) if ref else seen
    if schema.get("type") == "array":
        return field_rows(schema.get("items", {}), schemas, prefix + "[]", seen, depth)
    if "anyOf" in schema or "oneOf" in schema:
        return [row for sub in schema.get("anyOf", schema.get("oneOf", [])) if sub.get("type") != "null" for row in field_rows(sub, schemas, prefix, seen, depth)]
    rows = []
    for name, prop in schema.get("properties", {}).items():
        path = f"{prefix}.{name}" if prefix else name
        rows.append(f"| `{path}` | {cell(type_name(prop))} | {'是' if name in schema.get('required', []) else '否'} | {cell(notes(prop))} |")
        rows.extend(field_rows(prop, schemas, path, seen, depth + 1))
    return rows


def fields(schema, schemas):
    rows = field_rows(schema, schemas)
    return ["| 字段路径 | 类型 | 必需 | 说明 / 约束 |", "| --- | --- | --- | --- |", *rows, ""] if rows else []


def dependency_calls(dependant):
    calls = set()
    for child in dependant.dependencies:
        calls.add(child.call)
        calls.update(dependency_calls(child))
    return calls


def access(route):
    calls = dependency_calls(route.dependant)
    if deps.admin_required in calls:
        label = "管理员"
    elif deps.committee_required in calls:
        label = "班委及以上"
    elif deps.get_current_user in calls:
        label = "需登录"
    elif deps.get_optional_user in calls:
        label = "可匿名访问；登录后可附加本人状态"
    else:
        label = "无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明"
    if deps.get_current_student in calls:
        label += "；需绑定学生档案"
    if deps.require_cookie_auth in calls:
        label += "；仅浏览器 Cookie 会话，不接受访问令牌"
    return label


def health_route(app):
    # 只读取健康检查函数的声明，不执行 main.py 中的启动、迁移和后台任务。
    tree = ast.parse((ROOT / "backend/app/main.py").read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "health_check")
    decorator = next(d for d in node.decorator_list if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "get")
    path = ast.literal_eval(decorator.args[0])
    summary = next(ast.literal_eval(k.value) for k in decorator.keywords if k.arg == "summary")
    node.decorator_list = []
    scope = {"settings": settings}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "health_check", "exec"), scope)
    app.add_api_route(path, scope[node.name], methods=["GET"], summary=summary, tags=["健康检查"])
    return scope[node.name]()


def render_operation(path, method, op, route, schemas, example=None):
    summary = op.get("summary", op.get("operationId", path))
    out = [f"## {summary}", "", f"```http\n{method.upper()} {path}\n```", "", f"**访问条件：** {access(route)}", ""]
    desc = inspect.cleandoc(op.get("description", ""))
    if desc and desc != summary:
        out += [desc, ""]
    if op.get("deprecated"):
        out += ["> 此接口已标记废弃，请按接口说明迁移。", ""]
    params = op.get("parameters", [])
    if params:
        out += ["### 路径与查询参数", "", "| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |", "| --- | --- | --- | --- | --- |"]
        for p in params:
            schema = {**p.get("schema", {}), **({"description": p["description"]} if p.get("description") else {})}
            out += [f"| `{p['name']}` | {p['in']} | {'是' if p.get('required') else '否'} | {cell(type_name(schema))} | {cell(notes(schema))} |"]
        out += [""]
    for media, body in op.get("requestBody", {}).get("content", {}).items():
        schema = body.get("schema", {})
        out += ["### 请求体", "", f"媒体类型：`{media}`；请求体{'必填' if op['requestBody'].get('required') else '可省略'}。", "", f"模型：`{type_name(schema)}`。表中嵌套字段的必需性以所属对象存在为前提。", "", *fields(schema, schemas)]
    out += ["### 响应", ""]
    for code, response in op.get("responses", {}).items():
        if code == "422":
            continue
        desc = response.get("description", "")
        if desc == "Successful Response":
            desc = "成功"
        out += [f"**{code} · {desc}**", ""]
        for media, body in response.get("content", {}).items():
            schema = body.get("schema", {})
            out += [f"媒体类型：`{media}`；模型：`{type_name(schema)}`。", "", *fields(schema, schemas)]
            if not schema:
                out += ["此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。", ""]
    if example:
        out += ["```json", json.dumps(example, ensure_ascii=False, indent=2), "```", ""]
    out += ["[通用认证与错误处理](api)", "", "---", ""]
    return out


def api_routes(app):
    """兼容扁平路由及新版 FastAPI 的延迟挂载路由，包含挂载层依赖。"""
    for route in app.routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "effective_route_contexts"):
            for context in route.effective_route_contexts():
                if isinstance(context.original_route, APIRoute):
                    yield context


def main():
    app = FastAPI(title=settings.app_name, version=settings.app_version)
    app.include_router(api_router)
    health = health_route(app)
    spec = app.openapi()
    schemas = spec.get("components", {}).get("schemas", {})
    routes = {(r.path, method.lower()): r for r in api_routes(app) for method in r.methods}
    groups = {}
    total = 0
    for path, operations in spec["paths"].items():
        for method in METHODS:
            if method not in operations:
                continue
            op = operations[method]
            # 一个接口只归入首个 tag，不因多 tag 重复计数。
            tag = (op.get("tags") or ["其他"])[0]
            groups.setdefault(tag, []).append((path, method, op))
            total += 1
    catalog = json.loads(CATALOG.read_text())
    previous = [p for p in catalog if p.get("generated") == "api"]
    catalog = [p for p in catalog if p.get("generated") != "api"]
    generated = []
    overview = ["# API 参考", "", f"> 根据当前代码自动生成 · 版本 {settings.app_version} · {total} 个接口 · {len(groups)} 个模块。", "", "接口按模块分页面，参数、请求体、嵌套响应字段及访问条件取自路由与 OpenAPI。运行 `python3 scripts/gen_api_docs.py` 可一次更新全部模块、帮助目录和搜索索引。不要手工修改生成页。", "", "## 调用与认证", "", "路径已包含 `/api`，例如 `https://oa.example.com/api/inbox`。", "", "- 浏览器：通过登录流程取得 HttpOnly 会话 Cookie，后续同源请求自动携带。开启二次验证时应完成登录第二阶段；验证码相关请求须保留同一会话。", "- 脚本：在「账号安全 → 访问令牌」创建令牌，请求头使用 `Authorization: Bearer <令牌>`。令牌默认本人权限，签发范围不可高于账号角色，实际按两者较低者处理。标有「仅浏览器 Cookie 会话」的接口拒绝令牌。", "- 同时提供 Cookie 和本站 Bearer 令牌时优先校验令牌。不要把令牌放在 URL、前端配置或日志中。", "- 模块页标注的是通用依赖要求；本人范围、班委字段脱敏、分享口令、审批阶段等还由接口内部校验，以每个接口说明为准。", "", "```bash", 'curl -H "Authorization: Bearer <令牌>" https://oa.example.com/api/inbox', "```", "", "## 错误与响应", "", "| 状态 | 处理方式 |", "| --- | --- |", "| 401 | 登录失效、凭据错误或令牌失效；重新认证并检查凭据 |", "| 403 | 身份、数据范围或操作阶段不允许；不要无限重试 |", "| 404 | 资源不存在，或对当前身份不可见 |", "| 422 | 请求字段不符合约束；`detail` 通常是包含 `loc`、`msg`、`type` 的数组 |", "| 429 | 触发接口或令牌限流；按响应提示等待 |", "", '业务错误通常形如 `{"detail":"原因"}`，但 `detail` 也可能是数组或结构化对象。客户端应区分处理，不能假设它总是中文字符串。模块页只列 OpenAPI 明确声明的响应，不代表运行时只会返回这些状态。', "", "所有 `/api` 的 JSON 响应都在最外层带有 `statusOK`、`httpCode` 和 `respondTimestamp`（响应生成的 Unix 秒级时间戳），**仅 2xx 响应**额外带 `serverInfo`（含 `siteName`、`serverVersion`、`serverStatus`；非 2xx 整段不返回 `serverInfo`）：对象响应的业务字段与这些字段平级合并，数组或标量响应则把原值放在 `data` 中，错误响应同样带上述通用字段且 `statusOK=false`。`serverStatus` 当前为 `OK`（正常），并预留 `DEGRADED`（降级）、`MAINTENANCE`（维护）、`DOWN`（停机）等状态扩展。文件下载、图片、HTML、XML/iCal、重定向以及 204/304/HEAD 等非 JSON 响应原样返回。只有声明了 `page` / `page_size` 的接口才采用相应分页参数，字段、默认值和上限见各页。日期、日期时间遵从字段格式；很多业务时间采用无时区的北京时间，客户端不能统一按 UTC 解析。", "", "## 按模块查阅", "", "| 模块 | 接口数 |", "| --- | --- |"]
    for tag, items in groups.items():
        # 首个路径段稳定表达模块；同前缀多 tag 时增加 tag 的确定性编码。
        stem = re.sub(r"[^a-z0-9-]", "-", items[0][0].split("/")[2].lower()).strip("-") or "other"
        page_id = f"api-{stem}-{hashlib.sha1(tag.encode()).hexdigest()[:6]}"
        generated.append({"id": page_id, "group": "API 参考", "title": tag, "route": "/dashboard", "tabs": [], "generated": "api"})
        overview.append(f"| [{tag}]({page_id}) | {len(items)} |")
        out = [f"# API · {tag}", "", f"[返回 API 总览](api) · {len(items)} 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。", ""]
        for path, method, op in items:
            out += render_operation(path, method, op, routes[path, method], schemas, health if path == "/api/health" else None)
        (CONTENT / f"{page_id}.md").write_text(re.sub(r"\n---\s*$", "", "\n".join(out).rstrip()).rstrip() + "\n")
    (CONTENT / "api.md").write_text("\n".join(overview) + "\n")
    for p in previous:
        if p["id"] not in {g["id"] for g in generated}:
            (CONTENT / f"{p['id']}.md").unlink(missing_ok=True)
    CATALOG.write_text(json.dumps(catalog + generated, ensure_ascii=False, indent=2) + "\n")
    subprocess.run(["node", "scripts/help.mjs"], cwd=ROOT / "frontend", check=True)
    print(f"已更新 API 总览、{len(groups)} 个模块、{total} 个接口及目录和搜索索引")


if __name__ == "__main__":
    main()
