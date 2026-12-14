from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

import gradio as gr
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import Response

from .auth import (
    AuthError,
    User,
    authenticate,
    create_password_reset_token,
    get_user,
    register,
    reset_password,
)
from .config import settings
from .storage.migrations import apply_auth_migration
from .ui_gradio import build_demo

TEMPLATES = Jinja2Templates(
    directory=str(Path(__file__).resolve().parents[2] / "admin" / "templates")
)


def _session_user(request: Request) -> User | None:
    user_id = request.session.get("user_id")
    return get_user(user_id) if user_id is not None else None


def _auth_page(
    request: Request,
    *,
    active_tab: str = "login",
    error: str | None = None,
    message: str | None = None,
    email: str = "",
) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request=request,
        name="auth/index.html",
        context={
            "active_tab": active_tab,
            "email": email,
            "error": error,
            "message": message,
        },
    )


def create_app(
    secret_key: str | None = None,
    *,
    run_migrations: bool = True,
) -> FastAPI:
    signing_key = settings.secret_key if secret_key is None else secret_key

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if not signing_key:
            raise RuntimeError("SECRET_KEY doit être défini pour démarrer SmartFinder.")
        if run_migrations:
            apply_auth_migration()
        yield

    app = FastAPI(title="SmartFinder", lifespan=lifespan)
    app.add_middleware(SessionMiddleware, secret_key=signing_key)

    @app.get("/", include_in_schema=False)
    def home(request: Request) -> RedirectResponse:
        destination = "/app/" if _session_user(request) else "/auth"
        return RedirectResponse(destination, status_code=303)

    @app.get("/auth", response_class=HTMLResponse, include_in_schema=False)
    def auth_page(request: Request) -> Response:
        if _session_user(request):
            return RedirectResponse("/app/", status_code=303)
        active_tab = request.query_params.get("tab", "login")
        if active_tab not in {"login", "register"}:
            active_tab = "login"
        return _auth_page(
            request,
            active_tab=active_tab,
            message=request.query_params.get("message"),
        )

    @app.post("/auth/login", include_in_schema=False)
    def login(
        request: Request,
        email: Annotated[str, Form()],
        password: Annotated[str, Form()],
    ) -> Response:
        try:
            user = authenticate(email, password)
        except AuthError as error:
            return _auth_page(request, error=str(error), email=email.strip().casefold())
        if user is None:
            return _auth_page(
                request,
                error="Adresse email ou mot de passe incorrect.",
                email=email.strip().casefold(),
            )
        request.session.clear()
        request.session["user_id"] = user.id
        return RedirectResponse("/app/", status_code=303)

    @app.post("/auth/register", include_in_schema=False)
    def signup(
        request: Request,
        first_name: Annotated[str, Form()],
        last_name: Annotated[str, Form()],
        email: Annotated[str, Form()],
        password: Annotated[str, Form()],
    ) -> Response:
        try:
            user = register(first_name, last_name, email, password)
        except AuthError as error:
            return _auth_page(
                request,
                active_tab="register",
                error=str(error),
                email=email.strip().casefold(),
            )
        request.session.clear()
        request.session["user_id"] = user.id
        return RedirectResponse("/app/", status_code=303)

    @app.post("/auth/logout", include_in_schema=False)
    def logout(request: Request) -> RedirectResponse:
        request.session.clear()
        return RedirectResponse("/auth", status_code=303)

    @app.get(
        "/auth/forgot-password",
        response_class=HTMLResponse,
        include_in_schema=False,
    )
    def forgot_password_page(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request=request,
            name="auth/forgot_password.html",
            context={"error": None, "message": None, "reset_link": None},
        )

    @app.post("/auth/forgot-password", include_in_schema=False)
    def forgot_password(
        request: Request,
        email: Annotated[str, Form()],
    ) -> HTMLResponse:
        try:
            token = create_password_reset_token(email)
        except AuthError as error:
            return TEMPLATES.TemplateResponse(
                request=request,
                name="auth/forgot_password.html",
                context={"error": str(error), "message": None, "reset_link": None},
            )

        reset_link = None
        if token:
            reset_link = f"/auth/reset-password?{urlencode({'token': token})}"
        return TEMPLATES.TemplateResponse(
            request=request,
            name="auth/forgot_password.html",
            context={
                "error": None,
                "message": (
                    "Si un compte correspond à cette adresse, "
                    "un lien de réinitialisation a été créé."
                ),
                "reset_link": reset_link,
            },
        )

    @app.get(
        "/auth/reset-password",
        response_class=HTMLResponse,
        include_in_schema=False,
    )
    def reset_password_page(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request=request,
            name="auth/reset_password.html",
            context={
                "error": None,
                "token": request.query_params.get("token", ""),
            },
        )

    @app.post("/auth/reset-password", include_in_schema=False)
    def reset_password_submit(
        request: Request,
        token: Annotated[str, Form()],
        password: Annotated[str, Form()],
    ) -> Response:
        try:
            reset_password(token, password)
        except AuthError as error:
            return TEMPLATES.TemplateResponse(
                request=request,
                name="auth/reset_password.html",
                context={"error": str(error), "token": token},
            )
        return RedirectResponse(
            f"/auth?{urlencode({'message': 'Mot de passe modifié. Connectez-vous.'})}",
            status_code=303,
        )

    def gradio_auth_dependency(request: Request) -> str | None:
        user = _session_user(request)
        return str(user.id) if user else None

    gr.mount_gradio_app(
        app,
        build_demo(),
        path="/app",
        auth_dependency=gradio_auth_dependency,
    )
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.gradio_host, port=settings.gradio_port)
