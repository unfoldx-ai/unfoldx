"""Resource commands from the shipped OpenAPI: one parameter/description source for CLI and MCP."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .api import quote
from .errors import UnfoldxError

DOCUMENT = json.loads(Path(__file__).with_name("openapi.json").read_text(encoding="utf-8"))

UNIFIED_LANGUAGE_ENUM = ["English", "en", "Chinese", "zh"]
_LANGUAGE_MAP = {
    "english": "English",
    "en": "English",
    "英文": "English",
    "chinese": "Chinese",
    "zh": "Chinese",
    "中文": "Chinese",
}


def normalize_language(value) -> str:
    if not isinstance(value, str):
        raise UnfoldxError(
            "usage",
            f"Unsupported language {value!r}; choose from English, en, Chinese, zh.",
            code="invalid_arguments",
        )
    normalized = _LANGUAGE_MAP.get(value.strip().lower())
    if normalized is None:
        raise UnfoldxError(
            "usage",
            f"Unsupported language {value!r}; choose from English, en, Chinese, zh.",
            code="invalid_arguments",
        )
    return normalized


_CANONICAL_PREFERENCES = {
    "English": ("English", "en", "英文"),
    "Chinese": ("Chinese", "zh", "中文"),
}


def _extract_language_enum(node) -> list[str] | None:
    if isinstance(node, dict):
        lang = node.get("language")
        if (
            isinstance(lang, dict)
            and isinstance(lang.get("enum"), list)
            and any(isinstance(item, str) and item.strip().lower() in _LANGUAGE_MAP for item in lang["enum"])
        ):
            return list(lang["enum"])
        for val in node.values():
            found = _extract_language_enum(val)
            if found is not None:
                return found
    elif isinstance(node, list):
        for item in node:
            found = _extract_language_enum(item)
            if found is not None:
                return found
    return None


def encode_answer_language(value, raw_card: dict | None) -> str:
    canonical = normalize_language(value)
    raw_enum = _extract_language_enum(raw_card.get("answer_schema")) if isinstance(raw_card, dict) else None
    if not raw_enum:
        return canonical
    for candidate in _CANONICAL_PREFERENCES[canonical]:
        if candidate in raw_enum:
            return candidate
    allowed = _expand_language_enum(raw_enum)
    raise UnfoldxError(
        "usage",
        f"Language {value!r} is not supported by this card; choose from {', '.join(allowed)}.",
        code="invalid_arguments",
    )


def find_raw_question_card(client, run_id: str, question_id: str | None) -> dict | None:
    try:
        questions = client.get(f"/v2/runs/{quote(run_id)}/questions").get("questions") or []
    except UnfoldxError:
        return None
    for card in questions:
        if isinstance(card, dict) and (question_id is None or card.get("question_id") == question_id):
            return card
    return None


def _expand_language_enum(raw_enum: list) -> list[str]:
    allowed = {
        _LANGUAGE_MAP[item.strip().lower()]
        for item in raw_enum
        if isinstance(item, str) and item.strip().lower() in _LANGUAGE_MAP
    }
    expanded: list[str] = []
    if "English" in allowed:
        expanded.extend(["English", "en"])
    if "Chinese" in allowed:
        expanded.extend(["Chinese", "zh"])
    return expanded or list(raw_enum)


def _normalize_schema_language(node):
    if isinstance(node, dict):
        updated = {}
        for key, val in node.items():
            if (
                key == "language"
                and isinstance(val, dict)
                and isinstance(val.get("enum"), list)
                and any(isinstance(item, str) and item.strip().lower() in _LANGUAGE_MAP for item in val["enum"])
            ):
                updated[key] = {**val, "enum": _expand_language_enum(val["enum"])}
            else:
                updated[key] = _normalize_schema_language(val)
        return updated
    if isinstance(node, list):
        return [_normalize_schema_language(item) for item in node]
    return node


def _normalize_question_card(card):
    if not isinstance(card, dict):
        return card
    updated = dict(card)
    if isinstance(updated.get("answer_schema"), dict):
        updated["answer_schema"] = _normalize_schema_language(updated["answer_schema"])
    if isinstance(updated.get("answer_examples"), list):
        examples = []
        for ex in updated["answer_examples"]:
            if isinstance(ex, dict) and isinstance(ex.get("language"), str) and ex["language"].strip().lower() in _LANGUAGE_MAP:
                examples.append({**ex, "language": _LANGUAGE_MAP[ex["language"].strip().lower()]})
            else:
                examples.append(ex)
        updated["answer_examples"] = examples
    return updated


def normalize_question_payload(data):
    if not isinstance(data, dict):
        return data
    out = dict(data)
    if isinstance(out.get("question"), dict):
        out["question"] = _normalize_question_card(out["question"])
    if isinstance(out.get("questions"), list):
        out["questions"] = [_normalize_question_card(item) for item in out["questions"]]
    if isinstance(out.get("run"), dict):
        out["run"] = normalize_question_payload(out["run"])
    return out


def _validate_value(field: str, value, spec: dict) -> None:
    if "$ref" in spec:
        ref_name = spec["$ref"].rsplit("/", 1)[1]
        spec = DOCUMENT["components"]["schemas"].get(ref_name, spec)
    typ = spec.get("type")
    if typ == "string" and not isinstance(value, str):
        raise UnfoldxError("usage", f"Field {field!r} must be a string.", code="invalid_arguments")
    if typ == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
        raise UnfoldxError("usage", f"Field {field!r} must be an integer.", code="invalid_arguments")
    if typ == "number" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
        raise UnfoldxError("usage", f"Field {field!r} must be a number.", code="invalid_arguments")
    if typ == "boolean" and not isinstance(value, bool):
        raise UnfoldxError("usage", f"Field {field!r} must be a boolean.", code="invalid_arguments")
    if typ == "array":
        if not isinstance(value, list):
            raise UnfoldxError("usage", f"Field {field!r} must be an array.", code="invalid_arguments")
        item_spec = spec.get("items")
        if isinstance(item_spec, dict):
            for idx, item in enumerate(value):
                _validate_value(f"{field}[{idx}]", item, item_spec)
    if typ == "object":
        if not isinstance(value, dict):
            raise UnfoldxError("usage", f"Field {field!r} must be an object.", code="invalid_arguments")
        if isinstance(spec.get("properties"), dict):
            _validate_schema_values(spec, value)
    if "enum" in spec and value not in spec["enum"]:
        allowed = ", ".join(str(x) for x in spec["enum"])
        raise UnfoldxError("usage", f"Invalid {field!r}: {value!r} (choose from {allowed}).", code="invalid_arguments")


def _validate_schema_values(schema: dict, values: dict) -> None:
    props = schema.get("properties") or {}
    for field, spec in props.items():
        if field in values and values[field] is not None and isinstance(spec, dict):
            _validate_value(field, values[field], spec)


def _resolved(parameter):
    ref = parameter.get("$ref", "")
    return DOCUMENT["components"]["parameters"][ref.rsplit("/", 1)[1]] if ref else parameter


OPERATIONS = {
    op["operationId"]: (path, method.upper(), {
        **op, "parameters": [p for p in map(_resolved, methods.get("parameters", []) + op.get("parameters", []))
                             if p["name"] != "X-Unfoldx-Client"]})
    for path, methods in DOCUMENT["paths"].items()
    for method, op in methods.items()
    if isinstance(op, dict)
}
_CUSTOM_CLI_OPERATIONS = {"covers_upload"}
CLI_OPERATIONS = {
    name: entry
    for name, entry in OPERATIONS.items()
    if "x-cli" in entry[2] and name not in _CUSTOM_CLI_OPERATIONS
}


def parameters(op):
    return op.get("parameters", [])


def request_schema(op):
    return (
        op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
    )


def input_schema(op):
    body = request_schema(op)
    props = dict(body.get("properties", {}))
    required = list(body.get("required", []))
    for p in parameters(op):
        name = "command_id" if p["in"] == "header" else p["name"]
        props[name] = p["schema"]
        if p.get("required"):
            required.append(name)
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": body.get("additionalProperties", False),
    }


def _bool(value):
    if value not in ("true", "false"):
        raise argparse.ArgumentTypeError("use true or false")
    return value == "true"


def _json(value):
    try:
        return json.loads(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected JSON") from None


def add_parsers(sub, common, existing):
    groups = dict(existing)
    for name, (path, method, op) in CLI_OPERATIONS.items():
        group, action = op["x-cli"]
        if group not in groups:
            groups[group] = sub.add_parser(
                group, parents=[common], help=group + " resources"
            ).add_subparsers(dest=group + "_command", required=True)
        parser = groups[group].add_parser(
            action, parents=[common], help=op["summary"], description=op["description"]
        )
        parser.set_defaults(resource_operation=name)
        schema = input_schema(op)
        path_names = {p["name"] for p in parameters(op) if p["in"] == "path"}
        for field, spec in schema["properties"].items():
            flag = (
                field
                if field in path_names
                else "--"
                + (
                    "yes"
                    if field == "confirm"
                    else "query"
                    if field == "q"
                    else field.replace("_", "-")
                )
            )
            options = {"help": spec.get("description", field.replace("_", " "))}
            if field == "confirm":
                options.update(action="store_true", default=False)
            else:
                typ = spec.get("type", "string")
                options["type"] = {
                    "integer": int,
                    "number": float,
                    "boolean": _bool,
                    "object": _json,
                    "array": _json,
                }.get(typ, str)
                if "enum" in spec:
                    options["choices"] = spec["enum"]
                if field not in path_names:
                    options["default"] = None
            if field not in path_names:
                options["dest"] = field
            parser.add_argument(flag, **options)
        if request_schema(op):
            parser.add_argument(
                "--input-json",
                help="request body from a UTF-8 JSON file or -; do not mix with body flags",
            )
    return groups


def invoke(client, name, values):
    path, method, op = OPERATIONS[name]
    header = {}
    query = {}
    body = {}
    values = dict(values)
    schema = input_schema(op)
    if (
        request_schema(op).get("properties", {}).get("confirm")
        and values.get("confirm") is not True
    ):
        raise UnfoldxError(
            "usage",
            "Explicit confirmation required: --yes / confirm=true",
            code="confirmation_required",
        )
    missing = [k for k in schema["required"] if values.get(k) is None]
    if missing:
        raise UnfoldxError("usage", "Missing: " + ", ".join(missing), code="invalid_arguments")
    _validate_schema_values(schema, values)
    if name in ("submitRun", "catalog_voices") and values.get("language") is not None:
        values["language"] = normalize_language(values["language"])
    if name == "answerRun" and isinstance(values.get("answer"), dict) and values["answer"].get("language") is not None:
        normalize_language(values["answer"]["language"])
        raw_card = find_raw_question_card(client, values["run_id"], values.get("question_id"))
        values["answer"] = {
            **values["answer"],
            "language": encode_answer_language(values["answer"]["language"], raw_card),
        }
    if (
        name in ("schedules_create", "schedules_update")
        and isinstance(values.get("deliverable"), dict)
        and values["deliverable"].get("language") is not None
    ):
        values["deliverable"] = {
            **values["deliverable"],
            "language": normalize_language(values["deliverable"]["language"]),
        }
    for p in parameters(op):
        key = "command_id" if p["in"] == "header" else p["name"]
        value = values.pop(key, None)
        if value is None:
            continue
        if p["in"] == "path":
            path = path.replace("{" + p["name"] + "}", quote(value))
        elif p["in"] == "query":
            query[p["name"]] = value
        else:
            header[p["name"]] = value
    body = {k: v for k, v in values.items() if v is not None}
    if method == "GET":
        return normalize_question_payload(client.get(path, **query))
    try:
        response = normalize_question_payload(client.request(
            method, path, body=body, retries=2 if op.get("x-idempotent") else 0, headers=header
        ))
        key = header.get("Idempotency-Key")
        return {"command_id": key, **response} if key and isinstance(response, dict) else response
    except UnfoldxError as exc:
        key = header.get("Idempotency-Key") or body.get("command_id")
        if key:
            exc.details = {
                **(exc.details or {}),
                "command_id": key,
                "recovery_action": "Repeat this exact operation with the same command_id and unchanged body.",
            }
            exc.details.pop("recovery_command", None)
        raise


def dispatch(args, client, emit):
    _, _, op = OPERATIONS[args.resource_operation]
    fields = input_schema(op)["properties"]
    values = {k: getattr(args, k, None) for k in fields}
    source = getattr(args, "input_json", None)
    if source:
        body_keys = set(request_schema(op).get("properties", {}))
        if any(values.get(k) is not None and k != "confirm" for k in body_keys):
            raise UnfoldxError(
                "usage", "Do not mix --input-json with body flags", code="invalid_arguments"
            )
        try:
            raw = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
            data = json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            raise UnfoldxError(
                "usage", "Invalid JSON input: " + str(exc), code="invalid_json"
            ) from None
        if not isinstance(data, dict):
            raise UnfoldxError("usage", "Request body must be an object", code="invalid_json")
        if not request_schema(op).get("additionalProperties", False) and set(data) - body_keys:
            raise UnfoldxError(
                "usage",
                "Unknown body fields: " + ", ".join(sorted(set(data) - body_keys)),
                code="invalid_arguments",
            )
        # --yes is deliberate CLI consent even when the rest of the body comes from a file.
        values.update(data)
        if getattr(args, "confirm", False):
            values["confirm"] = True
    result = invoke(client, args.resource_operation, values)
    emit.result(result)
    return 0
