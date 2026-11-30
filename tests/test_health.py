import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app


@pytest.mark.asyncio
async def test_health():
    # Punto 7.4: ASGITransport por sí solo NO ejecuta el lifespan de FastAPI.
    # httpx >= 0.28 soporta pasar la app directamente para que sí lo ejecute.
    # Si tu versión de httpx no lo soporta, usa asgi-lifespan (LifespanManager).
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health")
        assert resp.status_code in (200, 503)
        assert "status" in resp.json() or "detail" in resp.json()
