"""DSML tool-call leak recovery (DeepSeek-family models via OpenAI-compatible gateways)."""

import json

import pytest

from agent.dsml_recovery import parse_dsml_tool_calls, recover_dsml_tool_calls
from agent.transports.types import NormalizedResponse

M = "\uff5c\uff5cDSML\uff5c\uff5c"


def leaked_two_calls() -> str:
    return (
        f"<{M}tool_calls>\n"
        f'<{M}invoke name="bash">\n'
        f'<{M}parameter name="command" string="true">ls -la /tmp</{M}parameter>\n'
        f"</{M}invoke>\n"
        f'<{M}invoke name="bash">\n'
        f'<{M}parameter name="command" string="true">which pdftotext</{M}parameter>\n'
        f"</{M}invoke>\n"
        f"</{M}tool_calls>"
    )


def test_parses_leaked_calls_and_strips_markup():
    calls, cleaned = parse_dsml_tool_calls(leaked_two_calls(), {"bash"})
    assert [c.name for c in calls] == ["bash", "bash"]
    assert json.loads(calls[0].arguments) == {"command": "ls -la /tmp"}
    assert cleaned == ""


def test_undeclared_tool_is_not_recovered():
    calls, cleaned = parse_dsml_tool_calls(leaked_two_calls(), {"read_file"})
    assert calls == []
    assert cleaned == ""


def test_surrounding_text_is_preserved():
    calls, cleaned = parse_dsml_tool_calls("checking now\n" + leaked_two_calls() + "\ndone", {"bash"})
    assert len(calls) == 2
    assert cleaned == "checking now\n\ndone"


def test_plain_text_untouched():
    text = "normal reply, <b>html</b>"
    calls, cleaned = parse_dsml_tool_calls(text, {"bash"})
    assert calls == []
    assert cleaned == text


def test_json_body_invoke():
    text = f'<{M}tool_calls><{M}invoke name="read_file">{{"path":"/etc/hosts"}}</{M}invoke></{M}tool_calls>'
    calls, _ = parse_dsml_tool_calls(text, {"read_file"})
    assert json.loads(calls[0].arguments) == {"path": "/etc/hosts"}


def test_non_string_parameter_is_json_decoded():
    text = (
        f'<{M}invoke name="read_file">'
        f'<{M}parameter name="limit" string="false">50</{M}parameter>'
        f"</{M}invoke>"
    )
    calls, _ = parse_dsml_tool_calls(text, {"read_file"})
    assert json.loads(calls[0].arguments) == {"limit": 50}


class _Agent:
    valid_tool_names = {"bash"}


def test_recovery_flips_finish_reason_and_clears_content():
    msg = NormalizedResponse(content=leaked_two_calls(), tool_calls=None, finish_reason="stop")
    out = recover_dsml_tool_calls(_Agent(), msg)
    assert out.finish_reason == "tool_calls"
    assert len(out.tool_calls) == 2
    assert out.content is None


def test_native_tool_calls_win_over_text():
    from agent.transports.types import ToolCall

    native = [ToolCall(id="call_1", name="bash", arguments='{"command": "echo hi"}')]
    msg = NormalizedResponse(content=leaked_two_calls(), tool_calls=native, finish_reason="tool_calls")
    out = recover_dsml_tool_calls(_Agent(), msg)
    assert out.tool_calls is native
    assert out.content == leaked_two_calls()
