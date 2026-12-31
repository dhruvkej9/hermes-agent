"""A message that arrives as the previous turn ends interrupts an agent with nothing left to stop. It is then
the next turn itself, so that interrupt must not abort it."""

import threading

import pytest

from agent.interrupt_control import InterruptControlMixin
from gateway.run import GatewayRunner
from tests.agent.test_steer import _bare_agent


def _reuse(agent):
    GatewayRunner._init_cached_agent_for_turn(agent, interrupt_depth=0)
    return agent._interrupt_requested


@pytest.mark.parametrize("message", ["next question", None], ids=["text", "media"])
def test_a_follow_ups_interrupt_does_not_reach_its_own_turn(message):
    agent = _bare_agent()
    InterruptControlMixin.interrupt(agent, message)
    assert _reuse(agent) is False
    assert agent._interrupt_message is None


def test_a_stop_and_a_system_interrupt_survive_reuse():
    stopped, system = _bare_agent(), _bare_agent()
    stopped._hard_interrupt_requested = threading.Event()
    stopped.hard_interrupt()
    system.interrupt("x", tool_reason="terminal batch timeout")
    assert _reuse(stopped) is True
    assert _reuse(system) is True
