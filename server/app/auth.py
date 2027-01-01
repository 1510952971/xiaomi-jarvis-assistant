from hmac import compare_digest

from fastapi import HTTPException, Request, WebSocket


def bearer_token(header: str) -> str:
    scheme, _, credentials = header.partition(" ")
    return credentials.strip() if scheme.lower() == "bearer" else ""


def matches(token: str, expected: str) -> bool:
    return bool(token) and compare_digest(token.encode(), expected.encode())


def require_auth(request: Request) -> None:
    expected = request.app.state.settings.jarvis_api_token.get_secret_value()
    if not matches(bearer_token(request.headers.get("authorization", "")), expected):
        raise HTTPException(401, "Invalid bearer token", headers={"WWW-Authenticate": "Bearer"})


def authorize_device(socket: WebSocket) -> bool:
    expected = socket.app.state.settings.jarvis_api_token.get_secret_value()
    return matches(bearer_token(socket.headers.get("authorization", "")), expected) or matches(
        socket.query_params.get("token", ""), expected
    )
