"""Container entrypoint: one model/limiter process, honoring the platform PORT."""

import os

import uvicorn


def server_port() -> int:
    try:
        port = int(os.getenv("PORT", "8000"))
    except ValueError as exc:
        raise ValueError("PORT must be an integer between 1 and 65535") from exc
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be an integer between 1 and 65535")
    return port


def main() -> None:
    uvicorn.run("app.main:app", host="0.0.0.0", port=server_port(), workers=1)


if __name__ == "__main__":
    main()
