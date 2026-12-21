from starlette.applications import Starlette
from starlette.routing import WebSocketRoute, Mount
from a2wsgi import WSGIMiddleware

from app import app as flask_app
from voice_server import voice_connection


app = Starlette(
    routes=[
        WebSocketRoute("/voice", voice_connection),
        Mount("/", app=WSGIMiddleware(flask_app))
    ]
)