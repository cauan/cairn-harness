"""A validator for the JSON Schema draft-07 common subset used by core.yaml `schemas`.

Supported: $ref (within the document), type, enum, const, required, properties, additionalProperties,
items, minItems, uniqueItems, minLength, pattern, minimum, oneOf.
When an unsupported keyword is encountered, it is reported as an error rather than silently passing.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

SUPPORTED = {
    "$ref", "type", "enum", "const", "required", "properties", "additionalProperties",
    "items", "minItems", "uniqueItems", "minLength", "pattern", "minimum", "oneOf",
    "description", "default",
}


@dataclass(frozen=True)
class SchemaError:
    path: str
    code: str
    message: str


def _type_ok(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    raise ValueError(f"unsupported type: {name}")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


class Validator:
    def __init__(self, root: dict):
        self.root = root

    def resolve(self, ref: str) -> dict:
        if not ref.startswith("#/"):
            raise ValueError(f"external $ref is not supported: {ref}")
        node: Any = self.root
        for part in ref[2:].split("/"):
            node = node[part]
        return node

    def validate(self, value: Any, schema: dict, path: str = "") -> list[SchemaError]:
        errors: list[SchemaError] = []
        unknown = set(schema) - SUPPORTED
        if unknown:
            return [SchemaError(path, "unsupported_keyword", f"validator does not support keyword: {sorted(unknown)}")]
        if "$ref" in schema:
            return self.validate(value, self.resolve(schema["$ref"]), path)
        if "oneOf" in schema:
            branches = [self.validate(value, branch, path) for branch in schema["oneOf"]]
            passed = [b for b in branches if not b]
            if len(passed) == 1:
                return []
            if len(passed) > 1:
                return [SchemaError(path, "oneOf_multiple", "matches more than one oneOf branch")]
            # Diagnostics: prefer reporting the internal errors of the branch matching the value's type (the branch with no top-level type error).
            # If the first branch (e.g. null) is reported just because error counts tie, it reads as "only null allowed" and hides the cause.
            typed = [b for b in branches if not any(e.path == path and e.code == "type" for e in b)]
            best = min(typed or branches, key=len)
            return best if best else [SchemaError(path, "oneOf_none", "matches none of the oneOf branches")]
        if "type" in schema:
            names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
            if not any(_type_ok(value, name) for name in names):
                return [SchemaError(path, "type", f"expected type {names}, got {type(value).__name__}")]
        if "const" in schema and value != schema["const"]:
            errors.append(SchemaError(path, "const", f"expected const {schema['const']!r}, got {value!r}"))
        if "enum" in schema and value not in schema["enum"]:
            errors.append(SchemaError(path, "enum", f"value outside allowed enum {schema['enum']}: {value!r}"))
        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                errors.append(SchemaError(path, "minLength", "string is too short"))
            if "pattern" in schema and not re.search(schema["pattern"], value):
                errors.append(SchemaError(path, "pattern", f"pattern mismatch: {value!r}"))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in schema and value < schema["minimum"]:
                errors.append(SchemaError(path, "minimum", f"below minimum {schema['minimum']}"))
        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                errors.append(SchemaError(path, "minItems", f"needs at least {schema['minItems']} items"))
            if schema.get("uniqueItems"):
                seen = [_canonical(v) for v in value]
                if len(seen) != len(set(seen)):
                    errors.append(SchemaError(path, "uniqueItems", "duplicate items"))
            if "items" in schema:
                for index, item in enumerate(value):
                    errors.extend(self.validate(item, schema["items"], f"{path}/{index}"))
        if isinstance(value, dict):
            properties = schema.get("properties", {})
            for key in schema.get("required", []):
                if key not in value:
                    errors.append(SchemaError(f"{path}/{key}", "required", f"missing required key: {key}"))
            additional = schema.get("additionalProperties", True)
            for key, item in value.items():
                child = f"{path}/{key}"
                if key in properties:
                    errors.extend(self.validate(item, properties[key], child))
                elif additional is False:
                    errors.append(SchemaError(child, "additionalProperties", f"key not allowed: {key}"))
                elif isinstance(additional, dict):
                    errors.extend(self.validate(item, additional, child))
        return errors


def definitions(contract: dict) -> dict:
    """Validator input using the schemas.document of contract (core.yaml) as root."""
    return contract["schemas"]["document"]


def validate_definition(contract: dict, name: str, value: Any) -> list[SchemaError]:
    root = definitions(contract)
    if name not in root.get("definitions", {}):
        return [SchemaError("", "definition_missing", f"contract has no {name} definition")]
    return Validator(root).validate(value, {"$ref": f"#/definitions/{name}"})
