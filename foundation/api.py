"""Local prototype API. Run only on loopback; not a production authentication design."""
from dataclasses import asdict
import os
import secrets
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Depends
from pydantic import BaseModel, Field
from .core import Router, Unavailable, demo_router


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def build_app(router: Router, token: str) -> FastAPI:
    if len(token) < 32:
        raise ValueError('ATLAS_TOKEN must contain at least 32 characters')
    app = FastAPI(title='Atlas Core Foundation', docs_url=None, redoc_url=None, openapi_url=None)

    def authorize(authorization: str = Header(default='')):
        expected = 'Bearer ' + token
        if not secrets.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, 'Unauthorized')

    @app.get('/health')
    def health():
        return {'status': 'ok', 'mode': 'simulation'}

    @app.post('/v1/chat', dependencies=[Depends(authorize)])
    def chat(message: Message):
        try:
            return asdict(router.ask(message.text))
        except ValueError:
            raise HTTPException(422, 'Invalid message') from None
        except Unavailable:
            raise HTTPException(503, 'No provider available within local limits') from None

    @app.get('/v1/usage', dependencies=[Depends(authorize)])
    def usage():
        return {'source': 'local_simulation', 'day_utc': router.usage.day(), 'attempts': router.usage.today()}

    return app


def create_app():
    token = os.environ.get('ATLAS_TOKEN', '')
    if len(token) < 32:
        raise ValueError('ATLAS_TOKEN must contain at least 32 characters')
    db = Path(os.environ.get('ATLAS_DB', 'atlas-local.sqlite3'))
    return build_app(demo_router(db), token)
