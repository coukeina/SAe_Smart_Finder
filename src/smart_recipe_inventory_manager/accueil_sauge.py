"""Lancement facultatif de l'accueil SmartFinder."""

from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .web_app import _session_user, app, settings

assets = Path(__file__).with_name("sauge")
app.mount("/sauge", StaticFiles(directory=assets), name="sauge")


@app.get("/", include_in_schema=False)
def accueil():
    return HTMLResponse((assets / "index.html").read_text(encoding="utf8"))


# Donner la priorité à l'accueil dans ce lancement uniquement.
app.router.routes.insert(0, app.router.routes.pop())


@app.get("/session-sauge", include_in_schema=False)
def session_sauge(request: Request):
    user = _session_user(request)
    profile = (
        None
        if user is None
        else {
            "first": user.first_name,
            "email": user.email,
            "full": user.full_name,
        }
    )
    return JSONResponse(profile, headers={"Cache-Control": "private, no-store"})


@app.middleware("http")
async def header_gradio(request, call_next):
    if request.url.path != "/app/" or request.method != "GET":
        return await call_next(request)
    request.scope["headers"] = [
        (k, v) for k, v in request.scope["headers"] if k.lower() != b"accept-encoding"
    ]
    response = await call_next(request)
    if (
        response.status_code != 200
        or "text/html" not in response.headers.get("content-type", "")
        or response.headers.get("content-encoding")
    ):
        return response
    body = b"".join([part async for part in response.body_iterator])
    body = body.replace(
        b"</head>", b'<script defer src="/sauge/menu.js"></script></head>', 1
    )
    result = HTMLResponse(body)
    result.raw_headers.extend(
        (k, v)
        for k, v in response.raw_headers
        if k.lower() not in {b"content-length", b"content-type", b"etag"}
    )
    return result


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.gradio_host, port=settings.gradio_port)
