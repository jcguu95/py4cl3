"""Canonical values and bounded validation; no foreign runtime or backend."""
import copy
import re


class ComponentError(ValueError):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def require(condition, code="InvalidValue", message=""):
    if not condition:
        raise ComponentError(code, message)


def uint(value, maximum=(1 << 64) - 1, code="InvalidValue"):
    require(type(value) is int and 0 <= value <= maximum, code)
    return value


def identifier(value):
    require(type(value) is str and 0 < len(value) <= 256, "InvalidIdentity")
    return value


def validate_value(value, max_depth=32, max_nodes=8192, max_text=1048576):
    remaining = max_nodes

    def visit(item, depth):
        nonlocal remaining
        remaining -= 1
        require(remaining >= 0 and depth <= max_depth, message="value budget exceeded")
        require(type(item) is dict and type(item.get("type")) is str)
        tag = item["type"]
        fields = {"boolean": "value", "integer": "decimal", "string": "value",
                  "bytes": "hex", "float32": "bits", "float64": "bits",
                  "null": "kind", "list": "items", "tuple": "items", "map": "entries"}
        require(tag in fields)
        key = fields[tag]
        require(set(item) == {"type", key})
        data = item[key]
        if tag == "boolean":
            require(type(data) is bool)
        elif tag == "integer":
            require(type(data) is str and len(data) <= max_text and
                    re.fullmatch(r"(?:0|-[1-9][0-9]*|[1-9][0-9]*)", data) is not None)
        elif tag == "string":
            require(type(data) is str and len(data) <= max_text)
            try:
                data.encode("utf-8", errors="strict")
            except UnicodeEncodeError as error:
                raise ComponentError("InvalidValue", "unpaired surrogate") from error
        elif tag in ["bytes", "float32", "float64"]:
            require(type(data) is str and len(data) <= max_text and len(data) % 2 == 0)
            require(re.fullmatch(r"[0-9a-f]*", data) is not None)
            if tag != "bytes":
                require(len(data) == (8 if tag == "float32" else 16))
        elif tag == "null":
            require(data in ["python-none", "js-null", "js-undefined"])
        elif tag in ["list", "tuple"]:
            require(type(data) is list and len(data) <= remaining)
            for child in data:
                visit(child, depth + 1)
        else:
            require(type(data) is list and len(data) * 2 <= remaining)
            for pair in data:
                require(type(pair) is list and len(pair) == 2)
                visit(pair[0], depth + 1)
                visit(pair[1], depth + 1)

    visit(value, 0)
    return copy.deepcopy(value)


def validate_message(message, max_depth=32, max_nodes=8192):
    require(type(message) is dict, "ProtocolError")
    try:
        kind = message.get("kind")
        fields = {"CALL": {"target", "arguments"}, "RESULT": {"result"}, "ERROR": {"error"}}
        require(type(kind) is str and kind in fields, "ProtocolError")
        require(set(message) == {"kind", "request", "epoch"} | fields[kind], "ProtocolError")
        identifier(message["request"])
        uint(message["epoch"])
        if kind == "CALL":
            identifier(message["target"])
            require(type(message["arguments"]) is list and len(message["arguments"]) <= max_nodes)
            validate_value({"type": "list", "items": message["arguments"]}, max_depth, max_nodes)
        elif kind == "RESULT":
            validate_value(message["result"], max_depth, max_nodes)
        else:
            error = message["error"]
            require(type(error) is dict and set(error) == {"code", "message", "type"})
            identifier(error["code"])
            identifier(error["type"])
            require(type(error["message"]) is str and len(error["message"]) <= 512)
            error["message"].encode("utf-8", errors="strict")
    except (ComponentError, UnicodeError) as error:
        raise ComponentError("ProtocolError", str(error)) from error
    return copy.deepcopy(message)
