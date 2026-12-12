"""Recover tool calls that a provider leaked as DSML *text* instead of structured ``tool_calls``.

DeepSeek-family models behind OpenAI-compatible gateways intermittently emit their internal
DSML markup as ordinary content::

    <｜｜DSML｜｜tool_calls>
    <｜｜DSML｜｜invoke name="bash">
    <｜｜DSML｜｜parameter name="command" string="true">ls -la</｜｜DSML｜｜parameter>
    </｜｜DSML｜｜invoke>
    </｜｜DSML｜｜tool_calls>

The runtime then treats the turn as a plain text reply: nothing executes and the raw markup
reaches the user. This module parses those blocks back into real tool calls and strips the
residue from the visible content, so the turn continues as if the provider had been well-behaved.

Recovery is deliberately conservative:

* only *declared* tool names are recovered (an unknown name is not executed);
* markup is removed from ``content`` whether or not a call is recovered, so DSML never leaks;
* a recovered call flips ``finish_reason`` to ``tool_calls`` so the turn takes the tool path.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Iterable, Optional

from agent.transports.types import ToolCall

logger = logging.getLogger("agent.dsml_recovery")

# The marker is ``<｜｜DSML｜｜tag>`` where ``｜`` is U+FF5C. Some providers emit plain ``|DSML|``.
_M = r"(?:[\uff5c|]{1,2}DSML[\uff5c|]{1,2}\s*)?"
_OPEN = r"<" + _M
_CLOSE = r"</" + _M

_WRAPPER_NAMES = r"(?:tool_calls|tool_call|calls|function_calls)"
_INVOKE_NAMES = r"(?:tool_invoke|invoke|function_call)"

_WRAPPER_RE = re.compile(_OPEN + _WRAPPER_NAMES + r"\s*>", re.IGNORECASE)
_WRAPPER_CLOSE_RE = re.compile(_CLOSE + _WRAPPER_NAMES + r"\s*>", re.IGNORECASE)
_INVOKE_RE = re.compile(
    _OPEN + _INVOKE_NAMES + r'\s+name="([^"]+)"\s*>(.*?)' + _CLOSE + _INVOKE_NAMES + r"\s*>",
    re.IGNORECASE | re.DOTALL,
)
_PARAM_RE = re.compile(
    _OPEN + r'parameter\s+name="([^"]+)"(?:\s+string="(true|false)")?\s*>(.*?)' + _CLOSE + r"parameter\s*>",
    re.IGNORECASE | re.DOTALL,
)
_ANY_DSML_RE = re.compile(r"<[\uff5c|]{1,2}DSML[\uff5c|]{1,2}", re.IGNORECASE)


def _coerce_value(raw: str, is_string: Optional[str]) -> Any:
    text = raw
    if is_string and is_string.lower() == "false":
        try:
            return json.loads(text)
        except (ValueError, TypeError):
            return text
    return text


def _arguments_from_invoke(body: str) -> Optional[str]:
    """Build the JSON arguments string for one invoke body."""
    params = _PARAM_RE.findall(body)
    if params:
        return json.dumps({name: _coerce_value(value, is_str) for name, is_str, value in params})
    stripped = body.strip()
    if not stripped:
        return "{}"
    try:
        parsed = json.loads(stripped)
    except (ValueError, TypeError):
        return None
    return json.dumps(parsed) if isinstance(parsed, dict) else None


def parse_dsml_tool_calls(text: str, allowed_names: Optional[Iterable[str]] = None) -> tuple[list[ToolCall], str]:
    """Parse DSML tool-call markup out of *text*.

    Returns ``(calls, cleaned_text)``. ``calls`` is empty when the text carries no recognisable
    or no allowed invoke block; ``cleaned_text`` always has DSML residue removed.
    """
    if not text or not isinstance(text, str):
        return [], text or ""

    has_marker = bool(_ANY_DSML_RE.search(text))
    has_wrapper = bool(_WRAPPER_RE.search(text))
    invokes = _INVOKE_RE.findall(text)
    if not invokes and not has_wrapper and not has_marker:
        return [], text

    allowed = {str(n) for n in allowed_names} if allowed_names else None
    calls: list[ToolCall] = []
    for raw_name, body in invokes:
        name = raw_name.strip()
        if allowed is not None and name not in allowed:
            logger.warning("dsml recovery: ignoring undeclared tool %r", name)
            continue
        arguments = _arguments_from_invoke(body)
        if arguments is None:
            logger.warning("dsml recovery: unparsable arguments for tool %r", name)
            continue
        calls.append(ToolCall(id=f"dsml_{uuid.uuid4().hex[:24]}", name=name, arguments=arguments))

    cleaned = _INVOKE_RE.sub("", text)
    cleaned = _WRAPPER_RE.sub("", cleaned)
    cleaned = _WRAPPER_CLOSE_RE.sub("", cleaned)
    cleaned = _ANY_DSML_RE.sub("", cleaned)
    cleaned = re.sub(r"</?[\uff5c|]{1,2}DSML[\uff5c|]{1,2}[^>]*>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return calls, cleaned


def recover_dsml_tool_calls(agent: Any, message: Any) -> Any:
    """Recover leaked DSML into ``message.tool_calls`` in place; return *message*.

    No-op unless the message has no native tool calls and its content contains DSML markup.
    """
    if message is None or getattr(message, "tool_calls", None):
        return message
    content = getattr(message, "content", None)
    if not isinstance(content, str):
        return message

    allowed = getattr(agent, "valid_tool_names", None)
    calls, cleaned = parse_dsml_tool_calls(content, allowed)
    message.content = cleaned or None
    if calls:
        message.tool_calls = calls
        message.finish_reason = "tool_calls"
        logger.warning("dsml recovery: recovered %d tool call(s) from leaked text", len(calls))
    else:
        logger.warning("dsml recovery: stripped DSML markup, no recoverable tool call")
    return message
