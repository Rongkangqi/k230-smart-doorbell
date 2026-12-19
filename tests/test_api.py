import json

import pytest
import pytest_asyncio
from aiohttp.test_utils import TestClient, TestServer

from cloud.main import SESSION, Home, create

HOST = "127.0.0.1:8443"
HEADERS = {"Host": HOST, "Origin": "https://" + HOST}
PASSWORD = "not-a-real-device-password"


@pytest_asyncio.fixture
async def client(tmp_path):
    (tmp_path / "gateway.json").write_text(json.dumps({"host": ["127.0.0.1"]}))
    (tmp_path / "admin.txt").write_text(PASSWORD)
    home = Home(tmp_path)
    app = create(home)
    app.cleanup_ctx.clear()
    async with TestClient(TestServer(app)) as browser:
        yield browser
    home.archive.db.close()


@pytest.mark.asyncio
async def test_no_anonymous_media(client):
    for path in ["/api/live", "/api/state", "/api/audio", "/api/clip/" + "f" * 32]:
        r = await client.get(path, headers=HEADERS)
        assert r.status == 401
        assert r.headers["Cache-Control"] == "no-store"


@pytest.mark.asyncio
async def test_origin_and_login_limit(client):
    route = "/api/login"
    r = await client.post(route, headers={"Host": HOST}, json={"password": PASSWORD})
    assert r.status == 403
    for _ in range(6):
        r = await client.post(route, headers=HEADERS, json={"password": "incorrect"})
        assert r.status == 401
    assert (await client.post(route, headers=HEADERS, json={"password": PASSWORD})).status == 429


@pytest.mark.asyncio
async def test_session_revocation(client):
    r = await client.post("/api/login", headers=HEADERS, json={"password": PASSWORD})
    cookie = r.cookies[SESSION]
    assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Strict"
    headers = dict(HEADERS, Cookie=SESSION + "=" + cookie.value)
    assert (await client.post("/api/logout", headers=headers)).status == 200
    assert (await client.get("/api/state", headers=headers)).status == 401
