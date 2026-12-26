"""Versioned, bounded JSON control frames; no invocation or delivery imports."""
import json
import struct
from .contract import ComponentError, require, uint, validate_message

MAGIC = b"P4J1"


def unique(pairs):
    output = {}
    for key, value in pairs:
        require(key not in output, "ProtocolError", "duplicate key")
        output[key] = value
    return output


def reject_constant(value):
    raise ComponentError("ProtocolError", "nonfinite JSON")


class Codec:
    def __init__(self, frame_bytes=4096, decoded_bytes=8192, nested_depth=8):
        for value in [frame_bytes, decoded_bytes, nested_depth]:
            uint(value, 1048576, "ProtocolError")
            require(value > 0, "ProtocolError")
        self.frame_bytes, self.decoded_bytes, self.nested_depth = frame_bytes, decoded_bytes, nested_depth
        self.decode_attempts = self.parse_calls = self.rejected_before_parse = 0

    def encode(self, message):
        message = validate_message(message, self.nested_depth, self.decoded_bytes)
        try:
            body = json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                              allow_nan=False).encode("utf-8")
        except (ValueError, UnicodeError) as error:
            raise ComponentError("ProtocolError", str(error)) from error
        require(len(body) <= self.decoded_bytes and len(body) + 8 <= self.frame_bytes, "ProtocolError")
        return MAGIC + struct.pack("!I", len(body)) + body

    def _preflight(self, frame):
        require(type(frame) is bytes and 8 <= len(frame) <= self.frame_bytes, "ProtocolError", "frame bounds")
        require(frame[:4] == MAGIC, "ProtocolError", "frame version")
        length = struct.unpack("!I", frame[4:8])[0]
        require(length <= self.decoded_bytes and length == len(frame) - 8, "ProtocolError", "body length")
        text = frame[8:].decode("utf-8", errors="strict")
        depth, quoted, escaped = 0, False, False
        for char in text:
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char in "[{":
                depth += 1
                # Typed maps/lists add several JSON containers per semantic level.
                # Guard the parser stack separately; validate_message enforces
                # the actual typed-value depth after this bounded parse.
                require(depth <= 4 * self.nested_depth + 4, "ProtocolError", "JSON nesting limit")
            elif char in "]}":
                depth -= 1
                require(depth >= 0, "ProtocolError", "JSON nesting")
        require(depth == 0 and not quoted, "ProtocolError", "incomplete JSON")
        return text

    def decode(self, frame):
        self.decode_attempts += 1
        try:
            text = self._preflight(frame)
        except (ComponentError, UnicodeError) as error:
            self.rejected_before_parse += 1
            raise ComponentError("ProtocolError", str(error)) from error
        self.parse_calls += 1
        try:
            message = json.loads(text, object_pairs_hook=unique, parse_constant=reject_constant)
            return validate_message(message, self.nested_depth, self.decoded_bytes)
        except (ValueError, TypeError, RecursionError) as error:
            raise ComponentError("ProtocolError", str(error)) from error
