import functools
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from site_server import FRONTEND, QuietHandler

from scripts.local_server import LocalServer


@pytest.fixture(scope="module")
def site() -> Iterator[str]:
    server = LocalServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(FRONTEND)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(autouse=True)
def close_pages(browser: Any) -> Iterator[None]:
    yield
    for context in browser.contexts:
        context.close()
