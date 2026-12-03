import functools

from aiohttp import web

from app.core import service
from app.domain.models import ItemType

API_PREFIX = "/api/progress/v1"


# ---------- вспомогательные функции ----------

def handle_errors(handler):
    """Превращает ошибки сервиса в JSON-ответы с нужным HTTP-статусом."""

    @functools.wraps(handler)
    async def wrapper(request: web.Request) -> web.Response:
        try:
            return await handler(request)
        except service.ServiceError as error:
            return web.json_response({"error": error.message}, status=error.status)

    return wrapper


def _id(request: web.Request, name: str) -> int:
    value = int(request.match_info[name])
    if value > service.MAX_ID:
        raise service.NotFoundError("Not found")
    return value


async def _read_json(request: web.Request):
    try:
        return await request.json()
    except ValueError:
        raise service.ValidationError("Request body must be valid JSON")


async def _read_optional_json(request: web.Request):
    """Тело запроса или None, если его нет."""
    if not (await request.read()).strip():
        return None
    return await _read_json(request)


def _pool(request: web.Request):
    return request.app["db"]


def _user(request: web.Request) -> int:
    return request["user_id"]


def _page(request: web.Request) -> tuple:
    return request.query.get("limit"), request.query.get("offset")


# ---------- фабрики однотипных обработчиков ----------

def _read(func, id_name: str):
    """GET по идентификатору."""

    @handle_errors
    async def handler(request):
        result = await func(_pool(request), _user(request), _id(request, id_name))
        return web.json_response(result)

    return handler


def _read_page(func, id_name: str):
    """GET списка с limit и offset."""

    @handle_errors
    async def handler(request):
        result = await func(
            _pool(request), _user(request), _id(request, id_name), *_page(request)
        )
        return web.json_response(result)

    return handler


def _write(func, id_name: str, status: int = 200):
    """POST и PATCH с JSON-телом."""

    @handle_errors
    async def handler(request):
        data = await _read_json(request)
        result = await func(
            _pool(request), _user(request), _id(request, id_name), data
        )
        return web.json_response(result, status=status)

    return handler


def _delete(func, id_name: str):
    @handle_errors
    async def handler(request):
        await func(_pool(request), _user(request), _id(request, id_name))
        return web.Response(status=204)

    return handler


def _completion_handlers(item_type: ItemType):
    """Получить, поставить, изменить и снять отметку занятия или события."""

    def args(request):
        return _pool(request), _user(request), item_type, _id(request, "item_id")

    @handle_errors
    async def get(request):
        return web.json_response(await service.get_completion(*args(request)))

    @handle_errors
    async def mark(request):
        data = await _read_optional_json(request)
        return web.json_response(
            await service.mark_completed(*args(request), data), status=201
        )

    @handle_errors
    async def change(request):
        data = await _read_json(request)
        return web.json_response(
            await service.update_completion(*args(request), data)
        )

    @handle_errors
    async def unmark(request):
        await service.unmark_completed(*args(request))
        return web.Response(status=204)

    return get, mark, change, unmark


# ---------- health и сводка ----------

async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "progress"})


@handle_errors
async def get_summary(request: web.Request) -> web.Response:
    return web.json_response(
        await service.get_summary(_pool(request), _user(request))
    )


# ---------- общий список задач и личные задачи ----------

@handle_errors
async def get_all_tasks(request: web.Request) -> web.Response:
    return web.json_response(
        await service.list_all_tasks(_pool(request), _user(request))
    )


@handle_errors
async def create_personal_task(request: web.Request) -> web.Response:
    data = await _read_json(request)
    result = await service.create_personal_task(_pool(request), _user(request), data)
    return web.json_response(result, status=201)


# ---------- регистрация маршрутов ----------

def setup_routes(app: web.Application) -> None:
    p = API_PREFIX
    router = app.router

    router.add_get(f"{p}/health", health)
    router.add_get(f"{p}/summary", get_summary)

    plan = p + r"/plans/{plan_id:\d+}"
    router.add_get(f"{plan}/progress", _read(service.get_plan_progress, "plan_id"))
    router.add_get(f"{plan}/history", _read_page(service.list_history, "plan_id"))

    # отметки
    for prefix, item_type in (("sessions", ItemType.SESSION), ("events", ItemType.EVENT)):
        path = p + "/" + prefix + r"/{item_id:\d+}/completion"
        get, mark, change, unmark = _completion_handlers(item_type)
        router.add_get(path, get)
        router.add_post(path, mark)
        router.add_patch(path, change)
        router.add_delete(path, unmark)

    # задачи
    router.add_get(f"{p}/tasks", get_all_tasks)
    router.add_post(f"{p}/tasks", create_personal_task)
    router.add_get(f"{plan}/tasks", _read(service.list_tasks, "plan_id"))
    router.add_post(f"{plan}/tasks", _write(service.create_task, "plan_id", 201))
    router.add_get(
        f"{plan}/task-history", _read_page(service.list_plan_task_history, "plan_id")
    )
    task = p + r"/tasks/{task_id:\d+}"
    router.add_get(task, _read(service.get_task, "task_id"))
    router.add_patch(task, _write(service.update_task, "task_id"))
    router.add_delete(task, _delete(service.delete_task, "task_id"))
    router.add_get(f"{task}/history", _read_page(service.list_task_history, "task_id"))

    # цели
    router.add_get(f"{plan}/goals", _read(service.list_goals, "plan_id"))
    router.add_post(f"{plan}/goals", _write(service.create_goal, "plan_id", 201))
    goal = p + r"/goals/{goal_id:\d+}"
    router.add_get(goal, _read(service.get_goal, "goal_id"))
    router.add_patch(goal, _write(service.update_goal, "goal_id"))
    router.add_delete(goal, _delete(service.delete_goal, "goal_id"))
