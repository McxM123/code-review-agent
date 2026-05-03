import asyncio
import os

from dotenv import load_dotenv
from web.api import create_app, get_coordinator, get_git_listener
from core.logger import setup_logging, get_logger

load_dotenv()

setup_logging(
    level=os.getenv("LOG_LEVEL", "INFO"),
    log_dir=os.getenv("LOG_DIR", "logs"),
    enable_json=os.getenv("LOG_JSON", "false").lower() == "true",
    enable_console=True,
)

logger = get_logger(__name__)

app = create_app()


async def startup():
    from database.models import init_db
    init_db()
    logger.info("Database initialized")

    coordinator = get_coordinator()
    git_listener = get_git_listener()

    await git_listener.start()
    logger.info("Git listener started")

    return coordinator, git_listener


async def shutdown(git_listener):
    await git_listener.stop()
    logger.info("Git listener stopped")


async def main():
    coordinator, git_listener = await startup()

    try:
        import uvicorn
        config = uvicorn.Config(
            app,
            host=os.getenv("HOST", "0.0.0.0"),
            port=int(os.getenv("PORT", "8000")),
            log_level="info",
        )
        server = uvicorn.Server(config)
        await server.serve()
    finally:
        await shutdown(git_listener)


if __name__ == "__main__":
    asyncio.run(main())
