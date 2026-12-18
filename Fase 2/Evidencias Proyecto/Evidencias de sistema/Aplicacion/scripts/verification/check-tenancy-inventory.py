"""Inventario estático TRV-01: contrasta el alcance con fuentes, sin importar la API.

Desde la raíz: python -B scripts/verification/check-tenancy-inventory.py
--inventory imprime la observación actual para revisar una actualización del contrato.
No conecta a servicios, lee configuración privada ni modifica archivos.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "websocket"}


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def literal(node: ast.expr) -> Any:
    return ast.literal_eval(node)


def keyword(call: ast.Call, name: str, default: Any = None) -> Any:
    for item in call.keywords:
        if item.arg == name:
            return literal(item.value)
    return default


def operations(tree: ast.Module, owner: str, prefix: str) -> list[str]:
    result = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            target = decorator.func
            if (not isinstance(target, ast.Attribute) or not isinstance(target.value, ast.Name)
                    or target.value.id != owner):
                continue
            if target.attr not in METHODS:
                if owner == "app" and target.attr == "exception_handler":
                    continue
                raise ValueError(f"Decorador sin clasificación: {ast.unparse(target)}")
            path = literal(decorator.args[0])
            if not isinstance(path, str):
                raise ValueError("La ruta debe ser literal para este inventario")
            hidden = " [hidden]" if not keyword(decorator, "include_in_schema", True) else ""
            result.append(f"{target.attr.upper()} {prefix}{path} -> {node.name}{hidden}")
    return result


def registered_routers(tree: ast.Module, entrypoint: str) -> tuple[list[dict[str, Any]], set[str]]:
    routers = []
    active = set()
    for node in tree.body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        if (not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)
                or call.func.value.id != "app" or call.func.attr != "include_router"):
            continue
        target = call.args[0]
        if not (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                and target.attr == "router"):
            raise ValueError("Revisar manualmente un include_router no literal")
        name = target.value.id
        active.add(name)
        router_tree = parse(ROOT / f"backend/app/routers/{name}.py")
        embedded = ""
        for declaration in router_tree.body:
            if (isinstance(declaration, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "router" for t in declaration.targets)
                    and isinstance(declaration.value, ast.Call)):
                embedded = keyword(declaration.value, "prefix", "")
        routers.append({"module": name, "operations": operations(
            router_tree, "router", keyword(call, "prefix", "") + embedded,
        )})
    direct = operations(tree, "app", "")
    if direct:
        routers.append({"module": entrypoint, "operations": direct})
    return routers, active


def candidate_inventory() -> dict[str, Any]:
    module = parse(ROOT / "backend/app/tenancy_candidate.py")
    factory = next((node for node in module.body if isinstance(node, ast.FunctionDef)
                    and node.name == "create_candidate_app"), None)
    if factory is None:
        raise ValueError("Falta la factoría candidata literal create_candidate_app")
    routers, _ = registered_routers(ast.Module(body=factory.body, type_ignores=[]), "tenancy_candidate")
    return {"entrypoint": "app.tenancy_candidate:create_candidate_app", "routers": routers}


def inventory() -> dict[str, Any]:
    routers, active = registered_routers(parse(ROOT / "backend/app/main.py"), "main")

    tables = []
    for path in sorted((ROOT / "backend/app/models").glob("*.py")):
        for node in parse(path).body:
            if not isinstance(node, ast.ClassDef):
                continue
            table = None
            foreign_keys = []
            unique = []
            tenant_column = False
            for field in node.body:
                if isinstance(field, ast.Assign):
                    if any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in field.targets):
                        table = literal(field.value)
                if not isinstance(field, ast.AnnAssign) or not isinstance(field.target, ast.Name):
                    continue
                column = field.target.id
                tenant_column |= column == "client_id"
                if isinstance(field.value, ast.Call) and keyword(field.value, "unique", False):
                    unique.append(column)
                if field.value is None:
                    continue
                for child in ast.walk(field.value):
                    if (isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
                            and child.func.id == "ForeignKey"):
                        foreign_keys.append(f"{column} -> {literal(child.args[0])} "
                                            f"({keyword(child, 'ondelete', 'NO ACTION')})")
            if table:
                tables.append({"name": table, "source": path.relative_to(ROOT).as_posix(),
                               "client_id_declared": tenant_column,
                               "foreign_keys": sorted(foreign_keys), "unique_columns": sorted(unique)})

    by_route: dict[str, list[str]] = defaultdict(list)
    for router in routers:
        for operation in router["operations"]:
            route, handler = operation.split(" -> ")
            by_route[route].append(f"{router['module']}.{handler}")
    return {
        "tables": sorted(tables, key=lambda table: table["name"]),
        "routers": routers,
        "unregistered_routers": [path.stem for path in sorted((ROOT / "backend/app/routers").glob("*.py"))
                                 if path.stem not in active | {"__init__"}],
        "duplicate_routes": {route: handlers for route, handlers in by_route.items() if len(handlers) > 1},
    }


def verify(observed: dict[str, Any]) -> dict[str, Any]:
    contract = json.loads((ROOT / "docs/trv01-cobertura.json").read_text(encoding="utf-8"))
    if contract["baseline"] != observed:
        raise ValueError("El inventario cambió: revisar --inventory y actualizar alcance/cobertura juntos")
    table_policies = contract["table_policies"]
    if set(table_policies) != {table["name"] for table in observed["tables"]}:
        raise ValueError("Todas las tablas observadas deben tener una política explícita")
    policies = contract["route_policies"]
    overrides = contract["handler_overrides"]
    known_handlers = set()
    counts: dict[str, int] = defaultdict(int)
    scenarios = set(contract["acceptance_ids"])
    for router in observed["routers"]:
        name = router["module"]
        for operation in router["operations"]:
            handler = operation.split(" -> ")[1].removesuffix(" [hidden]")
            identifier = f"{name}.{handler}"
            known_handlers.add(identifier)
            policy = overrides.get(identifier, policies.get(name))
            if not policy or policy["scope"] not in contract["scopes"]:
                raise ValueError(f"Operación sin política válida: {identifier}")
            if not policy["acceptance"] or not set(policy["acceptance"]) <= scenarios:
                raise ValueError(f"Operación sin aceptación trazable: {identifier}")
            counts[policy["scope"]] += 1
    if set(overrides) - known_handlers:
        raise ValueError("Hay excepciones de handler que no existen en las rutas observadas")
    if set(policies) - {router["module"] for router in observed["routers"]}:
        raise ValueError("Hay políticas de router que no corresponden al inventario")
    for table, policy in table_policies.items():
        if policy["scope"] not in {"tenant", "global_catalog"}:
            raise ValueError(f"Tabla sin clasificación: {table}")
        if not policy["acceptance"] or not set(policy["acceptance"]) <= scenarios:
            raise ValueError(f"Tabla sin aceptación trazable: {table}")
    candidate = contract.get("candidate_schema")
    if candidate:
        if candidate["activation"] != "opt_in" or candidate["business_runtime_isolation_verified"]:
            raise ValueError("El esquema candidato no acredita aislamiento runtime")
        for key in ("source", "config", "migration", "tests", "restore_verifier"):
            if not (ROOT / candidate[key]).is_file():
                raise ValueError(f"Falta artefacto del esquema candidato: {key}")
        if set(candidate["business_tables"]) != {
            name for name, policy in table_policies.items() if policy["scope"] == "tenant"
        }:
            raise ValueError("El candidato debe cubrir todas las tablas empresariales")
    runtime = contract.get("candidate_runtime")
    candidate_count = 0
    websocket_count = 0
    if runtime:
        if runtime["activation"] != "compose_override_opt_in" or runtime["default_api_isolated"]:
            raise ValueError("El candidato de contexto no activa el aislamiento de la API normal")
        for key in ("context", "factory", "auth", "schemas", "cookies", "business_router", "platform_router", "tests", "flutter_tests", "http_adapter", "http_tests"):
            if not (ROOT / runtime[key]).is_file():
                raise ValueError(f"Falta artefacto de contexto/auth candidato: {key}")
        if runtime["inventory"] != candidate_inventory():
            raise ValueError("Cambió el inventario candidato; revisar sus contratos/cobertura")
        handlers = set()
        candidate_routes = set()
        auth_count = 0
        for router in runtime["inventory"]["routers"]:
            for operation in router["operations"]:
                handler = f"{router['module']}.{operation.split(' -> ')[1].removesuffix(' [hidden]')}"
                handlers.add(handler)
                route = operation.split(" -> ")[0]
                if route in candidate_routes:
                    raise ValueError(f"Ruta candidata duplicada: {route}")
                candidate_routes.add(route)
                policy = runtime["handler_policies"].get(handler)
                if policy is None and runtime.get("reuse_business_policies"):
                    policy = overrides.get(handler, policies.get(router["module"]))
                if (not policy or not policy["acceptance"] or not set(policy["acceptance"]) <= scenarios
                        or policy["scope"] not in runtime["scopes"]):
                    raise ValueError(f"Handler candidato sin contrato/cobertura: {handler}")
                candidate_count += 1
                auth_count += router["module"] in {"tenant_auth", "platform_auth"}
                websocket_count += operation.startswith("WEBSOCKET ")
        if set(runtime["handler_policies"]) - handlers:
            raise ValueError("Políticas candidatas sin handler correspondiente")
    return {"status": "matched", "tables": len(observed["tables"]),
            "tenant_tables_planned": sum(p["scope"] == "tenant" for p in table_policies.values()),
            "declared_operations": sum(counts.values()), "operation_scopes": dict(sorted(counts.items())),
            "duplicate_routes": len(observed["duplicate_routes"]),
            "unregistered_routers": observed["unregistered_routers"],
            "candidate_revision": candidate["revision"] if candidate else None,
            "candidate_auth_operations": auth_count if runtime else 0,
            "candidate_http_operations": candidate_count - websocket_count,
            "candidate_websocket_operations": websocket_count,
            "behavior_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--inventory", action="store_true")
    modes.add_argument("--candidate-inventory", action="store_true")
    args = parser.parse_args()
    try:
        if args.candidate_inventory:
            result = candidate_inventory()
        else:
            observed = inventory()
            result = observed if args.inventory else verify(observed)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, SyntaxError, TypeError) as exc:
        print(f"TRV-01 inventory failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
