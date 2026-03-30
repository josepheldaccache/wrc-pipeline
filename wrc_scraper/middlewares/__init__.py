from wrc_scraper.middlewares.rotating_ua import RotatingUserAgentMiddleware
from wrc_scraper.middlewares.error_handler import ErrorHandlerMiddleware

__all__ = ["RotatingUserAgentMiddleware", "ErrorHandlerMiddleware"]
