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


def expect_value_error(arguments):
    try:
        SERVER.call_tool("cubism_preview", arguments)
    except ValueError:
        return
    raise AssertionError(f"Expected ValueError for {arguments!r}")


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

    print("Layer2Rig Lab Cubism Bridge checks passed.")


if __name__ == "__main__":
    main()
