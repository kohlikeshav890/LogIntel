"""Run LogIntel locally using its validated server settings."""

import uvicorn

from logintel.api.config import Settings
from logintel.api.main import create_app


def main() -> None:
    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=str(settings.host), port=settings.port,
                log_level=settings.log_level, lifespan="on", proxy_headers=False)


if __name__ == "__main__":
    main()
