#!/usr/bin/env python3
"""Small standard-library checks for the Cubism Bridge tool surface."""

import importlib.util
import pathlib


SERVER_PATH = pathlib.Path(__file__).with_name("server.py")
SPEC = importlib.util.spec_from_file_location("cubism_bridge_server", SERVER_PATH)
SERVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SERVER)


class FakeClient:
    def __init__(self):
        self.calls = []

    def call(self, method, data, version=None, edit=False):
        self.calls.append(
            {
                "method": method,
                "data": data,
                "version": version,
                "edit": edit,
            }
        )
        return {"Type": "Response", "Method": method, "Data": {}}


class FakeWebSocket:
    def __init__(self):
        self.sock = object()
        self.close_count = 0

    def close(self):
        self.sock = None
        self.close_count += 1


def make_transport_client(responder):
    client = object.__new__(SERVER.CubismClient)
    client.ws = FakeWebSocket()
    client.token = None
    client.registered = True
    client.lock = SERVER.threading.Lock()
    client._ensure = lambda edit=False: None
    client._send_and_receive = responder
    return client


def expect_value_error(arguments):
    try:
        SERVER.call_tool("cubism_preview", arguments)
    except ValueError:
        return
    raise AssertionError(f"Expected ValueError for {arguments!r}")


def expect_runtime_error(action, message_fragment):
    try:
        action()
    except RuntimeError as exc:
        assert message_fragment in str(exc)
        return
    raise AssertionError(f"Expected RuntimeError containing {message_fragment!r}")


def expect_connection_error(action, message_fragment):
    try:
        action()
    except ConnectionError as exc:
        assert message_fragment in str(exc)
        return
    raise AssertionError(f"Expected ConnectionError containing {message_fragment!r}")


def main():
    tools = {tool["name"]: tool for tool in SERVER.TOOLS}
    tool_names = set(tools)
    assert tool_names == {
        "cubism_status",
        "cubism_context",
        "cubism_read",
        "cubism_preview",
        "cubism_edit",
    }
    assert "cubism_preview" in tool_names
    assert SERVER.PREVIEW_METHODS == [
        "SetParameterValues",
        "ClearParameterValues",
    ]
    assert tools["cubism_status"]["annotations"]["readOnlyHint"] is True
    assert tools["cubism_read"]["annotations"]["readOnlyHint"] is True
    assert tools["cubism_preview"]["annotations"]["destructiveHint"] is False
    assert tools["cubism_edit"]["annotations"]["destructiveHint"] is True

    fake = FakeClient()
    SERVER.CLIENT = fake

    SERVER.call_tool(
        "cubism_preview",
        {
            "method": "SetParameterValues",
            "data": {
                "ModelUID": "model-1",
                "Parameters": [{"Id": "ParamAngleZ", "Value": 30.0}],
            },
        },
    )
    assert fake.calls[-1] == {
        "method": "SetParameterValues",
        "data": {
            "ModelUID": "model-1",
            "Parameters": [{"Id": "ParamAngleZ", "Value": 30.0}],
        },
        "version": "0.9.1",
        "edit": False,
    }

    SERVER.call_tool(
        "cubism_preview",
        {
            "method": "ClearParameterValues",
            "data": {"ModelUID": "model-1"},
        },
    )
    assert fake.calls[-1] == {
        "method": "ClearParameterValues",
        "data": {"ModelUID": "model-1"},
        "version": "0.9.1",
        "edit": False,
    }

    expect_value_error(
        {
            "method": "SetParameterValues",
            "data": {"ModelUID": "", "Parameters": []},
        }
    )
    expect_value_error(
        {
            "method": "SetParameterValues",
            "data": {
                "ModelUID": "model-1",
                "Parameters": [{"Id": "ParamAngleZ", "Value": True}],
            },
        }
    )
    expect_value_error(
        {
            "method": "UnsupportedPreviewMethod",
            "data": {"ModelUID": "model-1"},
        }
    )

    api_error_client = make_transport_client(
        lambda method, data, version=None: {
            "Type": "Error",
            "Method": method,
            "Data": {"ErrorType": "InvalidEditOperation"},
        }
    )
    expect_runtime_error(
        lambda: api_error_client.call(
            "EditBegin",
            {},
            version="1.1.0",
            edit=True,
        ),
        "InvalidEditOperation",
    )

    false_result_client = make_transport_client(
        lambda method, data, version=None: {
            "Type": "Response",
            "Method": method,
            "Data": {"Result": False},
        }
    )
    expect_runtime_error(
        lambda: false_result_client.call(
            "EditEnd",
            {"Cancel": False},
            version="1.1.0",
            edit=True,
        ),
        "Result=false",
    )

    read_attempts = {"count": 0}

    def fail_read(method, data, version=None):
        read_attempts["count"] += 1
        raise ConnectionError("read connection lost")

    read_retry_client = make_transport_client(fail_read)
    expect_connection_error(
        lambda: read_retry_client.call("GetParameters", {}, edit=False),
        "read connection lost",
    )
    assert read_attempts["count"] == 2

    edit_attempts = {"count": 0}

    def fail_edit(method, data, version=None):
        edit_attempts["count"] += 1
        raise ConnectionError("edit connection lost")

    edit_no_retry_client = make_transport_client(fail_edit)
    expect_runtime_error(
        lambda: edit_no_retry_client.call(
            "AddPart",
            {"ModelUID": "model-1"},
            version="1.1.0",
            edit=True,
        ),
        "did not retry",
    )
    assert edit_attempts["count"] == 1

    def permission_response(method, data, version=None):
        assert method in {"GetIsApproval", "GetIsEditApproval"}
        return {
            "Type": "Response",
            "Method": method,
            "Data": {"Result": False},
        }

    status_client = make_transport_client(permission_response)
    status_client.registered = False
    status_client.ws.sock = None
    status_client.token = "stored-token"
    connection_attempts = {"count": 0}

    def connect_status_client():
        connection_attempts["count"] += 1
        status_client.registered = True
        status_client.ws.sock = object()

    status_client._connect_and_register = connect_status_client
    status = status_client.status()
    assert connection_attempts["count"] == 1
    assert status["connected"] is True
    assert status["permission"] is False
    assert status["editPermission"] is False
    assert status["tokenStored"] is True

    captured_responses = []
    original_response = SERVER.response

    def capture_response(request_id, result=None, error=None):
        captured_responses.append(
            {
                "request_id": request_id,
                "result": result,
                "error": error,
            }
        )

    try:
        SERVER.response = capture_response
        SERVER.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"},
            }
        )
        assert captured_responses[-1]["result"]["protocolVersion"] == "2025-06-18"

        SERVER.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "initialize",
                "params": {"protocolVersion": "2099-01-01"},
            }
        )
        assert (
            captured_responses[-1]["result"]["protocolVersion"]
            == SERVER.SUPPORTED_MCP_PROTOCOL_VERSIONS[0]
        )

        SERVER.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "initialize",
                "params": {},
            }
        )
        assert captured_responses[-1]["error"]["code"] == -32602

        SERVER.handle(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "initialize",
                "params": "invalid",
            }
        )
        assert captured_responses[-1]["error"]["code"] == -32602
    finally:
        SERVER.response = original_response

    print("Layer2Rig Lab Cubism Bridge checks passed.")


if __name__ == "__main__":
    main()
