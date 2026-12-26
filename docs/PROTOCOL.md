# P4J1 socket contract

A Unix stream packet contains an unsigned 32-bit big-endian outer frame length,
then the four ASCII bytes `P4J1`, an unsigned 32-bit big-endian JSON byte length,
and strict UTF-8 JSON. The inner frame is at most 4096 bytes. JSON duplicate keys,
unexpected fields, malformed encoding and excessive nesting are rejected.

All messages have `kind`, `request` and `epoch`. CALL adds `target` and an array
of typed `arguments`; RESULT adds typed `result`; ERROR adds an object containing
`code`, `message`, and `type`. Epoch is currently 1. Replies must name an existing
outgoing request in that epoch. Unknown or conflicting replies do not complete
another request. Call targets name registered functions; no source evaluation
or dynamic code import is part of the wire protocol.

Typed values include boolean, decimal integer, string, hexadecimal bytes,
hexadecimal float64 bits, Python None, list, tuple and map entries. Native map
conversion rejects key collisions rather than silently overwriting a value.
The Common Lisp/Python supported subset excludes float32 and JavaScript nulls.
Semantic depth is limited separately from JSON envelope nesting.

For duplicate incoming requests, the endpoint checks the original call signature.
An executing duplicate does not emit a second invocation. A completed duplicate
returns its cached reply. A collision is rejected. The retention window is
bounded and never silently expires a request into a fresh execution.

Each implementation owns its runtime objects locally. Invocation arguments and
registered callbacks use strong roots; serialized values are copied. Shared
foreign storage and distributed object references are not implemented. Request
completion and root release are separate state transitions. UNKNOWN retains
accepted work and never implies successful completion or safe replay.

This contract provides in-session duplicate suppression, not durable exactly-once
side effects across process crashes or endpoint recreation. Multi-peer routing,
connection generations beyond the initial session, authentication, persistent
recovery and distributed GC require further implementation and validation.
