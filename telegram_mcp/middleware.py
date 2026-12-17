
class UploadSizeLimitMiddleware:
    """Enforce a request-body limit on the Telegram upload endpoint."""

    def __init__(self, app, max_body_size: int):
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope.get("path") != "/telegram/upload"
            or scope.get("method") != "POST"
        ):
            await self.app(scope, receive, send)
            return

        # Check Content-Length when provided.
        content_length = None

        for key, value in scope.get("headers", []):
            if key == b"content-length":
                try:
                    content_length = int(value)
                except ValueError:
                    await self._reject(send, 400, "Invalid Content-Length.")
                    return

        if content_length is not None:
            if content_length < 0:
                await self._reject(send, 400, "Invalid Content-Length.")
                return

            if content_length > self.max_body_size:
                await self._reject(send, 413, "Upload request is too large.")
                return

        # Read and buffer the request body before multipart parsing.
        body_messages = []
        total_size = 0

        while True:
            message = await receive()

            if message["type"] == "http.disconnect":
                return

            if message["type"] != "http.request":
                continue

            body = message.get("body", b"")
            total_size += len(body)

            if total_size > self.max_body_size:
                await self._reject(
                    send,
                    413,
                    "Upload request is too large.",
                )
                return

            body_messages.append(message)

            if not message.get("more_body", False):
                break

        # Replay the bounded body to the actual application.
        index = 0

        async def replay_receive():
            nonlocal index

            if index < len(body_messages):
                message = body_messages[index]
                index += 1
                return message

            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)

    async def _reject(self, send, status_code: int, message: str):
        import json

        body = json.dumps({"error": message}).encode("utf-8")

        await send({
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        })

        await send({
            "type": "http.response.body",
            "body": body,
        })
