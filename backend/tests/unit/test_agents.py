import asyncio

import pytest

from app.application.agents import generate_assessment, generate_knowledge, generate_plan


@pytest.mark.parametrize("entrypoint", [generate_knowledge, generate_assessment, generate_plan])
def test_unimplemented_agents_fail_explicitly(entrypoint):
    with pytest.raises(NotImplementedError, match="尚未实现"):
        asyncio.run(entrypoint(input=object(), tools=object(), model=object()))
