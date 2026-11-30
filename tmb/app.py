import asyncio
from contextlib import suppress
from io import BytesIO
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import UUID
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
import segno

from .catalog import Catalog
from .engine import DomainError, Engine
from .network import connection_info, discover_adapters
from .storage import Conflict, Service

WEB = Path(__file__).resolve().parent / 'web'


class CommandMeta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action_id: UUID
    expected_revision: int = Field(ge=0, strict=True)
    game_id: UUID | None = None


class CreateCommand(CommandMeta):
    tyrant_id: str = Field(max_length=40)


class ActionCommand(CommandMeta):
    kind: Literal['counter', 'next', 'return', 'return_same_day', 'replace', 'add_specials', 'update_specials', 'set_reward', 'reset']
    payload: dict = Field(default_factory=dict)


def create_app(data_dir: Path, db_path: Path, port=8000, adapters_provider=None):
    catalog = Catalog.load(data_dir)
    service = Service(db_path, Engine(catalog))
    service.engine.validate_saved(service.read_internal()['game'])
    app = FastAPI(title='TMB Companion', docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    lock = asyncio.Lock()
    subscribers = set()
    adapters = (adapters_provider or discover_adapters)()

    def network():
        return connection_info(port, adapters)

    @app.middleware('http')
    async def same_origin(request: Request, call_next):
        origin = request.headers.get('origin')
        if request.method == 'POST' and origin and urlsplit(origin).netloc != request.headers.get('host'):
            return JSONResponse({'detail':'Недопустимый источник запроса.'},status_code=403)
        return await call_next(request)

    @app.exception_handler(DomainError)
    async def domain_error(request, exc):
        return JSONResponse({'detail':str(exc)}, status_code=422)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({'detail':str(exc), 'state':service.snapshot()}, status_code=409)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(request, exc):
        return JSONResponse({'detail':'Не удалось сохранить игру. Проверьте доступ к файлу сохранения и повторите действие.'}, status_code=503)

    @app.get('/api/state')
    async def state():
        return service.snapshot()

    @app.get('/api/tyrants')
    async def tyrants():
        return catalog.tyrants_public()

    async def execute(command, kind, payload):
        async with lock:
            before = service.read_internal()['revision']
            snapshot = service.command(str(command.action_id), command.expected_revision,
                                       str(command.game_id) if command.game_id else None, kind, payload)
            if snapshot['revision'] != before:
                for queue in subscribers:
                    if queue.full():
                        queue.get_nowait()
                    queue.put_nowait(snapshot)
            return snapshot

    @app.post('/api/game')
    async def create(command: CreateCommand):
        return await execute(command, 'create', {'tyrant_id':command.tyrant_id})

    @app.post('/api/actions')
    async def action(command: ActionCommand):
        return await execute(command, command.kind, command.payload)

    @app.websocket('/ws')
    async def websocket(ws: WebSocket):
        origin = ws.headers.get('origin')
        if origin and urlsplit(origin).netloc != ws.headers.get('host'):
            await ws.close(code=1008)
            return
        await ws.accept()
        queue = asyncio.Queue(maxsize=1)
        async with lock:
            subscribers.add(queue)
            queue.put_nowait(service.snapshot())

        async def send():
            while True:
                snapshot = await queue.get()
                await asyncio.wait_for(ws.send_json(snapshot), timeout=5)

        async def receive():
            while True:
                await ws.receive_text()

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                with suppress(WebSocketDisconnect, RuntimeError, asyncio.TimeoutError):
                    task.result()
        finally:
            subscribers.discard(queue)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with suppress(RuntimeError, WebSocketDisconnect):
                await ws.close()

    @app.get('/media/{card_id}/{side}')
    async def media(card_id: str, side: str):
        card = catalog.cards.get(card_id)
        if not card or side not in ('front', 'back', 'audio'):
            return JSONResponse({'detail':'Карта не найдена.'}, status_code=404)
        return FileResponse(getattr(card,side), media_type='audio/mpeg' if side=='audio' else 'image/png',
                            headers={'Cache-Control':'public, max-age=86400'})

    @app.get('/api/connection')
    async def connection():
        return network()

    @app.get('/api/connection/qr')
    async def qr(ip: str):
        address = next((a for a in network()['addresses'] if a['ip'] == ip), None)
        if not address:
            raise DomainError('Выберите доступный сетевой адрес.')
        stream = BytesIO()
        segno.make_qr(address['url'], error='m').save(stream, kind='svg', scale=8, border=4, light='white', dark='black')
        return Response(stream.getvalue(), media_type='image/svg+xml', headers={'Cache-Control':'no-store'})

    @app.get('/')
    async def index():
        return RedirectResponse('/game') if service.read_internal()['game'] else FileResponse(WEB / 'index.html')

    @app.get('/game')
    async def game():
        return FileResponse(WEB / 'index.html') if service.read_internal()['game'] else RedirectResponse('/')

    @app.get('/favicon.ico', include_in_schema=False)
    async def favicon():
        return Response(status_code=204)

    app.mount('/static', StaticFiles(directory=WEB, check_dir=False), name='static')
    app.mount('/system', StaticFiles(directory=data_dir / 'system', check_dir=False), name='system')
    return app
