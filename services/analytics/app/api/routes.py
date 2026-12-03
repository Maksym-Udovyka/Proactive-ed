import functools

from aiohttp import web

from app.core import service, shares
from app.core.errors import ServiceError, ValidationError

API_PREFIX = "/api/analytics/v1"


def handle_errors(handler):
    """Превращает ошибки сервиса в JSON-ответы с нужным HTTP-статусом."""

    @functools.wraps(handler)
    async def wrapper(request: web.Request) -> web.Response:
        try:
            return await handler(request)
        except ServiceError as error:
            return web.json_response({"error": error.message}, status=error.status)

    return wrapper


async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "analytics"})


def _report(func):
    """GET-отчёт текущего пользователя с параметрами в строке запроса."""

    @handle_errors
    async def handler(request: web.Request) -> web.Response:
        result = await func(request.app["db"], request["user_id"], request.query)
        return web.json_response(result)

    return handler


@handle_errors
async def create_share(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except ValueError:
        raise ValidationError("Request body must be valid JSON")
    result = await shares.create_share(request.app["db"], request["user_id"], data)
    return web.json_response(result, status=201)


@handle_errors
async def list_shares(request: web.Request) -> web.Response:
    return web.json_response(
        await shares.list_shares(request.app["db"], request["user_id"])
    )


@handle_errors
async def revoke_share(request: web.Request) -> web.Response:
    await shares.revoke_share(
        request.app["db"], request["user_id"], int(request.match_info["share_id"])
    )
    return web.Response(status=204)


@handle_errors
async def get_shared(request: web.Request) -> web.Response:
    return web.json_response(
        await shares.get_shared(request.app["db"], request.match_info["token"])
    )


def setup_routes(app: web.Application) -> None:
    app.router.add_get(f"{API_PREFIX}/health", health)
    app.router.add_get(f"{API_PREFIX}/statistics", _report(service.get_statistics))
    app.router.add_get(f"{API_PREFIX}/dynamics", _report(service.get_dynamics))
    app.router.add_get(f"{API_PREFIX}/insights", _report(service.get_insights))

    # ссылки на свою статистику
    app.router.add_get(f"{API_PREFIX}/shares", list_shares)
    app.router.add_post(f"{API_PREFIX}/shares", create_share)
    app.router.add_delete(API_PREFIX + r"/shares/{share_id:\d+}", revoke_share)
    app.router.add_get(
        API_PREFIX + r"/shared/{token:[A-Za-z0-9_-]{1,64}}", get_shared
    )
