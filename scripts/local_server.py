"""A threaded local web server for the site, used by the browser tests and the scripts that drive the site.

Python's default listen backlog is 5 connections. A browser loading one page opens more than that at once, and
on macOS the connections past the backlog are reset, so a page could load without one of its scripts and its
buttons would do nothing. This server queues up to 128.
"""

from http.server import ThreadingHTTPServer


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 128
