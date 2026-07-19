#!/usr/bin/env python3
"""Local MCP bridge for Live2D Cubism Editor's External Integration API."""

import base64
import hashlib
import json
import os
import pathlib
import secrets
import socket
import struct
import sys
import threading
import time
import uuid


HOST = os.environ.get("CUBISM_HOST", "127.0.0.1")
PORT = int(os.environ.get("CUBISM_PORT", "22033"))
TOKEN_FILE = pathlib.Path(
    os.environ.get(
        "CUBISM_TOKEN_FILE",
        "~/.codex/layer2rig-lab/cubism-token.json",
    )
).expanduser()
PLUGIN_NAME = "Layer2Rig Lab"
APPROVAL_METHODS = {
    "GetIsApproval",
    "GetIsEditApproval",
}
SUPPORTED_MCP_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
)

READ_METHODS = [
    "GetAPIVersion",
    "GetCurrentDocumentUID",
    "GetCurrentEditMode",
    "GetCurrentModelUID",
    "GetDeformerStructure",
    "GetDocument",
    "GetDocuments",
    "GetIsApproval",
    "GetIsEditApproval",
    "GetObject",
    "GetParameterGroups",
    "GetParameterKeys",
    "GetParameterStructure",
    "GetParameterValues",
    "GetParameters",
    "GetPartStructure",
]

PREVIEW_METHODS = [
    "SetParameterValues",
    "ClearParameterValues",
]

EDIT_METHODS = [
    "AddParameter",
    "AddParameterGroup",
    "AddParameterKey",
    "AddPart",
    "AddRotationDeformer",
    "AddSelectedObjects",
    "AddWarpDeformer",
    "ClearSelectedObjects",
    "DeleteObject",
    "DeleteParameter",
    "DeleteParameterGroup",
    "DeleteParameterKey",
    "EditArtMesh",
    "EditBegin",
    "EditEnd",
    "EditGlue",
    "EditParameter",
    "EditParameterGroup",
    "EditPart",
    "EditRotationDeformer",
    "EditSendLog",
    "EditSendProgress",
    "EditWarpDeformer",
    "MoveObjectOnPartsPalette",
    "MoveParameter",
    "MoveParameterGroup",
    "MoveParameterKey",
]


def log(message):
    print(f"[cubism-bridge] {message}", file=sys.stderr, flush=True)


def redact(value):
    if isinstance(value, dict):
        return {
            key: ("<redacted>" if key.lower() == "token" else redact(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


class WebSocketClient:
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.sock = None

    def connect(self):
        self.close()
        sock = socket.create_connection((self.host, self.port), timeout=5)
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        request = (
            "GET / HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(request.encode("ascii"))
        response = bytearray()
        while b"\r\n\r\n" not in response:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("Cubism closed the WebSocket handshake")
            response.extend(chunk)
            if len(response) > 65536:
                raise ConnectionError("Cubism returned an oversized handshake")
        header = bytes(response).split(b"\r\n\r\n", 1)[0]
        if not header.startswith(b"HTTP/1.1 101"):
            raise ConnectionError("Cubism rejected the WebSocket handshake")
        expected = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        )
        if expected.lower() not in header.lower():
            raise ConnectionError("Cubism returned an invalid WebSocket handshake")
        sock.settimeout(15)
        self.sock = sock

    def _recv_exact(self, size):
        chunks = bytearray()
        while len(chunks) < size:
            chunk = self.sock.recv(size - len(chunks))
            if not chunk:
                raise ConnectionError("Cubism closed the connection")
            chunks.extend(chunk)
        return bytes(chunks)

    def _send_frame(self, opcode, payload=b""):
        if self.sock is None:
            raise ConnectionError("WebSocket is not connected")
        mask = secrets.token_bytes(4)
        length = len(payload)
        if length < 126:
            header = struct.pack("!BB", 0x80 | opcode, 0x80 | length)
        elif length <= 65535:
            header = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, length)
        else:
            header = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, length)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.sock.sendall(header + mask + masked)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def receive_text(self):
        fragments = bytearray()
        active = False
        while True:
            first, second = struct.unpack("!BB", self._recv_exact(2))
            final = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else None
            payload = self._recv_exact(length)
            if mask:
                payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
            if opcode == 0x8:
                raise ConnectionError("Cubism closed the WebSocket")
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x1:
                fragments = bytearray(payload)
                active = True
            elif opcode == 0x0 and active:
                fragments.extend(payload)
            else:
                continue
            if final:
                return fragments.decode("utf-8")

    def close(self):
        if self.sock is not None:
            try:
                self._send_frame(0x8)
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None


class CubismClient:
    def __init__(self):
        self.ws = WebSocketClient(HOST, PORT)
        self.token = self._load_token()
        self.registered = False
        self.lock = threading.Lock()

    def _load_token(self):
        try:
            data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            token = data.get("token")
            return token if isinstance(token, str) and token else None
        except Exception:
            return None

    def _save_token(self, token):
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp = TOKEN_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps({"token": token}), encoding="utf-8")
        temp.chmod(0o600)
        temp.replace(TOKEN_FILE)

    def _message(self, method, data, request_id, version=None, token=True):
        result = {
            "Timestamp": int(time.time() * 1000),
            "RequestId": request_id,
            "Type": "Request",
            "Method": method,
            "Data": data,
        }
        if version:
            result["Version"] = version
        if token and self.token:
            result["Token"] = self.token
        return result

    def _send_and_receive(self, method, data, version=None, token=True):
        request_id = uuid.uuid4().hex
        payload = self._message(method, data, request_id, version=version, token=token)
        self.ws.send_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        while True:
            response = json.loads(self.ws.receive_text())
            if response.get("RequestId") == request_id:
                return response

    def _connect_and_register(self):
        self.ws.connect()
        registration = {"Name": PLUGIN_NAME, "Path": str(pathlib.Path(__file__).resolve().parent)}
        if self.token:
            registration["Token"] = self.token
        response = self._send_and_receive(
            "RegisterPlugin", registration, version="0.9.0", token=False
        )
        if response.get("Type") == "Error":
            error = response.get("Data", {}).get("ErrorType", "UnknownError")
            raise RuntimeError(f"Cubism registration failed: {error}")
        token = response.get("Data", {}).get("Token") or response.get("Token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("Cubism registration did not return a token")
        if token != self.token:
            self.token = token
            self._save_token(token)
        self.registered = True

    def _ensure_connected(self):
        if not self.registered or self.ws.sock is None:
            self._connect_and_register()

    def _ensure(self, edit=False):
        self._ensure_connected()
        method = "GetIsEditApproval" if edit else "GetIsApproval"
        result = self._send_and_receive(method, {})
        approved = result.get("Type") == "Response" and result.get("Data", {}).get("Result") is True
        if not approved:
            permission = "Edit（编辑）" if edit else "Allow（允许）"
            raise PermissionError(
                f"请在 Cubism 的“外部应用程序集成的设置”中为“{PLUGIN_NAME}”勾选“{permission}”。"
            )

    def _check_response(self, method, response):
        if not isinstance(response, dict):
            raise RuntimeError(f"Cubism {method} returned a non-object response")
        response_type = response.get("Type")
        data = response.get("Data")
        data = data if isinstance(data, dict) else {}
        if response_type == "Error":
            error_type = data.get("ErrorType", "UnknownError")
            raise RuntimeError(f"Cubism {method} failed: {error_type}")
        if response_type != "Response":
            raise RuntimeError(
                f"Cubism {method} returned an unexpected response type: {response_type!r}"
            )
        if method not in APPROVAL_METHODS and data.get("Result") is False:
            raise RuntimeError(f"Cubism {method} reported Result=false")

    def call(self, method, data, version=None, edit=False):
        with self.lock:
            attempt_count = 1 if edit else 2
            for attempt in range(attempt_count):
                try:
                    self._ensure(edit=edit)
                    response = self._send_and_receive(method, data, version=version)
                    self._check_response(method, response)
                    return redact(response)
                except (ConnectionError, OSError, socket.timeout) as exc:
                    self.ws.close()
                    self.registered = False
                    if edit:
                        raise RuntimeError(
                            "Cubism edit connection failed; the operation outcome may be "
                            "unknown, so the bridge did not retry it"
                        ) from exc
                    if attempt + 1 == attempt_count:
                        raise
            raise RuntimeError("Cubism connection failed")

    def status(self):
        with self.lock:
            try:
                self._ensure_connected()
                normal = self._send_and_receive("GetIsApproval", {})
                edit = self._send_and_receive("GetIsEditApproval", {})
                return {
                    "connected": True,
                    "host": HOST,
                    "port": PORT,
                    "permission": normal.get("Data", {}).get("Result") is True,
                    "editPermission": edit.get("Data", {}).get("Result") is True,
                    "tokenStored": bool(self.token),
                }
            except Exception as exc:
                self.ws.close()
                self.registered = False
                return {
                    "connected": False,
                    "host": HOST,
                    "port": PORT,
                    "error": str(exc),
                    "tokenStored": bool(self.token),
                }


CLIENT = CubismClient()


TOOLS = [
    {
        "name": "cubism_status",
        "description": "Check the local Cubism Editor connection and both permission levels.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {
            "title": "Check Cubism connection",
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "cubism_context",
        "description": "Read the current Cubism edit mode, document UID, model UID, and open documents.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {
            "title": "Read current Cubism context",
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "cubism_read",
        "description": "Call an allow-listed read-only Cubism External Integration API method.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "method": {"type": "string", "enum": READ_METHODS},
                "data": {"type": "object", "default": {}},
                "version": {"type": "string", "description": "Optional Cubism API version, such as 1.0.1."},
            },
            "required": ["method"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Read from Cubism",
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "cubism_preview",
        "description": (
            "Set or clear transient Cubism parameter values without editing the model definition. "
            "Read the values back after setting them, and clear or restore them after inspection."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "method": {"type": "string", "enum": PREVIEW_METHODS},
                "data": {"type": "object", "default": {}},
                "version": {
                    "type": "string",
                    "description": "Optional Cubism API version. Defaults to 0.9.1.",
                },
            },
            "required": ["method"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Control Cubism parameter preview",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "cubism_edit",
        "description": "Call an allow-listed Cubism 5.4 Alpha editing API. Use EditBegin/EditEnd transactions and verify the result in Cubism.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "method": {"type": "string", "enum": EDIT_METHODS},
                "data": {"type": "object", "default": {}},
                "version": {"type": "string", "description": "Optional Cubism API version."},
            },
            "required": ["method"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Edit the Cubism model",
            "readOnlyHint": False,
            "destructiveHint": True,
            "openWorldHint": False,
        },
    },
]


def text_result(value, is_error=False):
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(redact(value), ensure_ascii=False, indent=2),
            }
        ],
        "isError": is_error,
    }


def call_tool(name, arguments):
    if name == "cubism_status":
        return text_result(CLIENT.status())
    if name == "cubism_context":
        context = {}
        calls = [
            ("editMode", "GetCurrentEditMode", "0.9.0"),
            ("document", "GetCurrentDocumentUID", "0.9.3"),
            ("model", "GetCurrentModelUID", "0.9.1"),
            ("documents", "GetDocuments", "0.9.1"),
        ]
        for key, method, version in calls:
            context[key] = CLIENT.call(method, {}, version=version)
        return text_result(context)
    if name == "cubism_read":
        method = arguments.get("method")
        if method not in READ_METHODS:
            raise ValueError("Method is not in the read-only allow list")
        return text_result(
            CLIENT.call(
                method,
                arguments.get("data") or {},
                version=arguments.get("version"),
                edit=False,
            )
        )
    if name == "cubism_preview":
        method = arguments.get("method")
        if method not in PREVIEW_METHODS:
            raise ValueError("Method is not in the preview-control allow list")
        data = arguments.get("data") or {}
        model_uid = data.get("ModelUID")
        if not isinstance(model_uid, str) or not model_uid:
            raise ValueError("ModelUID must be a non-empty string")
        if method == "SetParameterValues":
            parameters = data.get("Parameters")
            if not isinstance(parameters, list) or not parameters:
                raise ValueError("Parameters must be a non-empty array")
            for parameter in parameters:
                if not isinstance(parameter, dict):
                    raise ValueError("Each parameter must be an object")
                parameter_id = parameter.get("Id")
                value = parameter.get("Value")
                if not isinstance(parameter_id, str) or not parameter_id:
                    raise ValueError("Each parameter Id must be a non-empty string")
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("Each parameter Value must be a number")
        return text_result(
            CLIENT.call(
                method,
                data,
                version=arguments.get("version") or "0.9.1",
                edit=False,
            )
        )
    if name == "cubism_edit":
        method = arguments.get("method")
        if method not in EDIT_METHODS:
            raise ValueError("Method is not in the editing allow list")
        return text_result(
            CLIENT.call(
                method,
                arguments.get("data") or {},
                version=arguments.get("version"),
                edit=True,
            )
        )
    raise ValueError(f"Unknown tool: {name}")


def response(request_id, result=None, error=None):
    message = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
    sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def negotiate_mcp_protocol_version(requested):
    if requested in SUPPORTED_MCP_PROTOCOL_VERSIONS:
        return requested
    return SUPPORTED_MCP_PROTOCOL_VERSIONS[0]


def handle(message):
    method = message.get("method")
    request_id = message.get("id")
    if request_id is None:
        return
    if method == "initialize":
        params = message.get("params")
        if not isinstance(params, dict):
            response(
                request_id,
                error={
                    "code": -32602,
                    "message": "initialize params must be an object",
                },
            )
            return
        requested_version = params.get("protocolVersion")
        if not isinstance(requested_version, str) or not requested_version:
            response(
                request_id,
                error={
                    "code": -32602,
                    "message": "initialize requires a non-empty protocolVersion",
                    "data": {
                        "supported": list(SUPPORTED_MCP_PROTOCOL_VERSIONS),
                    },
                },
            )
            return
        response(
            request_id,
            {
                "protocolVersion": negotiate_mcp_protocol_version(requested_version),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "layer2rig-cubism", "version": "0.1.0"},
                "instructions": (
                    "Use read tools freely. Treat cubism_preview as a transient state change: "
                    "read values back and clear or restore them after inspection. Treat cubism_edit "
                    "as a model-changing action and verify every edit in Cubism."
                ),
            },
        )
    elif method == "ping":
        response(request_id, {})
    elif method == "tools/list":
        response(request_id, {"tools": TOOLS})
    elif method == "tools/call":
        params = message.get("params") or {}
        try:
            result = call_tool(params.get("name"), params.get("arguments") or {})
        except Exception as exc:
            log(f"tool error: {type(exc).__name__}: {exc}")
            result = text_result({"error": str(exc), "type": type(exc).__name__}, is_error=True)
        response(request_id, result)
    else:
        response(request_id, error={"code": -32601, "message": f"Method not found: {method}"})


def main():
    log(f"starting; Cubism endpoint ws://{HOST}:{PORT}")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            handle(json.loads(line))
        except Exception as exc:
            log(f"invalid request: {type(exc).__name__}: {exc}")
    CLIENT.ws.close()


if __name__ == "__main__":
    main()
