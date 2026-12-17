from unittest.mock import patch
from aiohttp import ClientSession, CookieJar, web
import pytest
from custom_components.skoleintra.api import SkoleintraClient, SkoleintraError


async def test_real_http(socket_enabled, aiohttp_server):
    async def ok(request):
        return web.Response(text="æøå")
    async def bad(request):
        return web.Response(status=500)
    app = web.Application(); app.router.add_get("/ok", ok); app.router.add_get("/bad", bad)
    server = await aiohttp_server(app)
    async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as s:
        c = SkoleintraClient(s, "testskole", "a", "b")
        with pytest.raises(SkoleintraError, match="ukendt adresse"):
            await c._request("GET", str(server.make_url("/ok")))
        with patch("custom_components.skoleintra.api._trusted", return_value=True):
            assert (await c._request("GET", str(server.make_url("/ok"))))[0] == "æøå"
            with pytest.raises(SkoleintraError, match="500"):
                await c._request("GET", str(server.make_url("/bad")))
