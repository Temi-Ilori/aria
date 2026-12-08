"""Gunicorn settings for the dashboard container.

    gunicorn --config gunicorn.conf.py "dashboard.app:create_app()"

Everything is overridable with environment variables, so Kubernetes can tune
it without rebuilding the image.
"""
import os

# Listen on all interfaces inside the container. Containers have their own
# network namespace; "0.0.0.0" here is not exposed to the host unless a port
# is published (compose) or a Service routes to it (Kubernetes).
bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

# The dashboard is light (a few DB reads per request). 2 workers per
# container; scale out with more replicas rather than more workers.
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))
# On SIGTERM (Kubernetes rollout/scale-down), finish in-flight requests.
graceful_timeout = 20

accesslog = "-"
access_log_format = "%(m)s %(U)s %(s)s"

# Route gunicorn's own logs through ARIA's JSON formatter.
logconfig_dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "trader.logging_setup.JsonFormatter", "service": "dashboard"},
    },
    "filters": {
        "access": {"()": "dashboard.access_log.AccessLogFilter"},
    },
    "handlers": {
        "stdout": {"class": "logging.StreamHandler", "formatter": "json",
                   "stream": "ext://sys.stdout"},
        "access": {"class": "logging.StreamHandler", "formatter": "json",
                   "filters": ["access"], "stream": "ext://sys.stdout"},
    },
    "loggers": {
        "gunicorn.error": {"handlers": ["stdout"], "level": "INFO", "propagate": False},
        "gunicorn.access": {"handlers": ["access"], "level": "INFO", "propagate": False},
    },
}
