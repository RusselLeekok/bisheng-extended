from contextlib import asynccontextmanager
from pathlib import Path
import subprocess
import sys
import time

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, ORJSONResponse
from loguru import logger

from bisheng.api import router, router_rpc
from bisheng.common.errcode import BaseErrorCode
from bisheng.common.exceptions.auth import AuthJWTException
from bisheng.common.init_data import init_default_data
from bisheng.common.services.config_service import settings
from bisheng.core.context import initialize_app_context, close_app_context
from bisheng.core.logger import set_logger_config
from bisheng.services.utils import initialize_services, teardown_services
from bisheng.utils.http_middleware import CustomMiddleware, WebSocketLoggingMiddleware
from bisheng.utils.threadpool import thread_pool

_celery_worker_process: subprocess.Popen | None = None
_linsight_worker_process: subprocess.Popen | None = None
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_CELERY_WORKER_ALIVE_KEY = 'celery_worker_alive_queues'
_CELERY_WORKER_ALIVE_TIMEOUT = 30
_LINSIGHT_WORKER_HEARTBEAT_PATTERN = 'linsight:node:heartbeat:*'
_LINSIGHT_WORKER_NUM = 1
_LINSIGHT_WORKER_MAX_CONCURRENCY = 1


def _is_celery_worker_alive(queue: str = 'knowledge_celery') -> bool:
    try:
        from bisheng.core.cache.redis_manager import get_redis_client_sync

        redis_client = get_redis_client_sync()
        alive_timestamp = redis_client.hget(_CELERY_WORKER_ALIVE_KEY, queue)
        if not alive_timestamp:
            return False
        if isinstance(alive_timestamp, bytes):
            alive_timestamp = alive_timestamp.decode('utf-8')
        return int(time.time()) - int(alive_timestamp) <= _CELERY_WORKER_ALIVE_TIMEOUT
    except Exception as exc:
        logger.warning('check_celery_worker_alive_failed queue={} error={}', queue, exc)
        return False


def _start_celery_worker() -> subprocess.Popen | None:
    if _is_celery_worker_alive():
        logger.info('celery worker already alive, skip auto start')
        return None

    logger.info('auto_start_celery_worker cwd={}', _BACKEND_ROOT)
    return subprocess.Popen(
        [sys.executable, '-m', 'bisheng.run_celery'],
        cwd=str(_BACKEND_ROOT),
    )


def _stop_celery_worker(process: subprocess.Popen | None):
    if not process or process.poll() is not None:
        return
    logger.info('auto_stop_celery_worker pid={}', process.pid)
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        logger.warning('celery worker did not stop in time, killing pid={}', process.pid)
        process.kill()
        process.wait(timeout=5)


def _is_linsight_worker_alive() -> bool:
    try:
        from bisheng.core.cache.redis_manager import get_redis_client_sync

        redis_client = get_redis_client_sync()
        redis_connection = getattr(redis_client, 'connection', None)
        if redis_connection is None:
            return False
        heartbeat_keys = redis_connection.keys(_LINSIGHT_WORKER_HEARTBEAT_PATTERN)
        return bool(heartbeat_keys)
    except Exception as exc:
        logger.warning('check_linsight_worker_alive_failed error={}', exc)
        return False


def _start_linsight_worker() -> subprocess.Popen | None:
    if _is_linsight_worker_alive():
        logger.info('linsight worker already alive, skip auto start')
        return None

    logger.info(
        'auto_start_linsight_worker cwd={} worker_num={} max_concurrency={}',
        _BACKEND_ROOT,
        _LINSIGHT_WORKER_NUM,
        _LINSIGHT_WORKER_MAX_CONCURRENCY,
    )
    return subprocess.Popen(
        [
            sys.executable,
            '-m',
            'bisheng.linsight.worker',
            '--worker_num',
            str(_LINSIGHT_WORKER_NUM),
            '--max_concurrency',
            str(_LINSIGHT_WORKER_MAX_CONCURRENCY),
        ],
        cwd=str(_BACKEND_ROOT),
    )


def _stop_linsight_worker(process: subprocess.Popen | None):
    if not process or process.poll() is not None:
        return
    logger.info('auto_stop_linsight_worker pid={}', process.pid)
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        logger.warning('linsight worker did not stop in time, killing pid={}', process.pid)
        process.kill()
        process.wait(timeout=5)


def handle_http_exception(req: Request, exc: Exception) -> ORJSONResponse:
    if isinstance(exc, HTTPException):
        msg = {
            'status_code': exc.status_code,
            'status_message': exc.detail['error'] if isinstance(exc.detail, dict) else exc.detail
        }
    elif isinstance(exc, BaseErrorCode):
        data = {'exception': str(exc), **exc.kwargs} if exc.kwargs else {'exception': str(exc)}
        msg = {'status_code': exc.code, 'status_message': exc.message,
               'data': data}
    else:
        logger.exception('Unhandled exception')
        msg = {'status_code': 500, 'status_message': str(exc)}
    logger.error(f'{req.method} {req.url} {str(exc)}')
    return ORJSONResponse(content=msg)


def handle_request_validation_error(req: Request, exc: RequestValidationError) -> ORJSONResponse:
    msg = {'status_code': status.HTTP_422_UNPROCESSABLE_ENTITY, 'status_message': exc.errors()}
    logger.error(f'{req.method} {req.url} {str(exc.errors())[:100]}')
    return ORJSONResponse(content=msg)


_EXCEPTION_HANDLERS = {
    HTTPException: handle_http_exception,
    RequestValidationError: handle_request_validation_error,
    BaseErrorCode: handle_http_exception,
    Exception: handle_http_exception
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _celery_worker_process, _linsight_worker_process
    await initialize_app_context(config=settings)
    initialize_services()
    await init_default_data()
    _celery_worker_process = _start_celery_worker()
    _linsight_worker_process = _start_linsight_worker()
    # LangfuseInstance.update()
    try:
        yield
    finally:
        _stop_linsight_worker(_linsight_worker_process)
        _stop_celery_worker(_celery_worker_process)
        teardown_services()
        thread_pool.tear_down()
        await close_app_context()


def create_app():
    """Create the FastAPI app and include the router."""

    app = FastAPI(
        default_response_class=ORJSONResponse,
        exception_handlers=_EXCEPTION_HANDLERS,
        lifespan=lifespan,
    )

    origins = [
        '*',
    ]

    @app.get('/health')
    def get_health():
        return {'status': 'OK'}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=['*'],
        allow_headers=['*'],
    )

    app.add_middleware(CustomMiddleware)
    app.add_middleware(WebSocketLoggingMiddleware)

    @app.exception_handler(AuthJWTException)
    def authjwt_exception_handler(request: Request, exc: AuthJWTException):
        return JSONResponse(status_code=401, content={'detail': str(exc)})

    app.include_router(router)
    app.include_router(router_rpc)
    if settings.debug:
        import tracemalloc
        tracemalloc.start()

    return app


app = create_app()

if __name__ == '__main__':
    import uvicorn

    set_logger_config(settings.logger_conf)

    uvicorn.run(app, host='0.0.0.0', port=7860, workers=1, log_config=None)
