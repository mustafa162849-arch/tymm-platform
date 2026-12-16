import pytest

from tymm.seed import seed_graph, seed_rules


@pytest.fixture()
def graph():
    return seed_graph()


@pytest.fixture()
def rules():
    return seed_rules()
