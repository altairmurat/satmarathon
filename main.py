import logging
import os

import uvicorn

from app.config import load_settings
from app.server import create_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)


def create_asgi_app():
    return create_app(load_settings())


if __name__ == "__main__":
    cfg = load_settings()
    port = int(os.getenv("PORT", str(cfg.port)))
    uvicorn.run(create_app(cfg), host="0.0.0.0", port=port)
