from pathlib import Path
import pytest

from lamplux.settings import SAMPLE_NAME
from lamplux.maintenance_cutoffs.contracts import Windows
from lamplux.lamp_inventory.service import inspect_feed
from lamplux.process import prepare_batch


@pytest.fixture(scope='session')
def source_bytes() -> bytes:
    root = Path(__file__).resolve().parent.parent
    return (root/'sample_data'/SAMPLE_NAME).read_bytes()


@pytest.fixture(scope='session')
def source(source_bytes):
    return inspect_feed(source_bytes)


@pytest.fixture(scope='session')
def prepared(source_bytes):
    return prepare_batch(source_bytes,Windows())
