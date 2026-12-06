import asyncio

import pytest

from app.application.agents import generate_plan


def test_unimplemented_planning_agent_fails_explicitly():
    with pytest.raises(NotImplementedError, match="尚未实现"):
        asyncio.run(generate_plan(input=object(), tools=object(), model=object()))
