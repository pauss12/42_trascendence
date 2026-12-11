import logging
import time

logger = logging.getLogger("battleship.access")

# Prometheus scrapes /metrics every 15s: logging it would only add noise.
_SKIP_PREFIXES = ("/metrics",)


class QuietClientErrorsMiddleware:
    """Sends 4xx as 200 to the web app, so the browser console stays clean.

    Only when the request asks for it with "X-Quiet-Errors: 1". The real status
    travels in "X-Error-Status". It must be the outermost middleware, so logs
    and metrics still record the real status.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.headers.get("X-Quiet-Errors") == "1" and 400 <= response.status_code < 500:
            response["X-Error-Status"] = str(response.status_code)
            response.status_code = 200
        return response


class AccessLogMiddleware:
    """Logs one line per HTTP request (method, path, status, duration, user)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = self.get_response(request)

        if request.path.startswith(_SKIP_PREFIXES):
            return response

        status = response.status_code
        user = getattr(request, "user", None)
        level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
        logger.log(
            level,
            "%s %s %s",
            request.method,
            request.path,
            status,
            extra={
                "method": request.method,
                "path": request.path,
                "status_code": status,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                "user_id": user.id if user is not None and user.is_authenticated else None,
                "client_ip": request.META.get("REMOTE_ADDR"),
            },
        )
        return response
