import time
from collections import defaultdict, deque
from fastapi import HTTPException, Request, status

# only 5 attempts giving to user 

class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 5, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None: 
        now = time.monotonic()
        window = self._attempts[key]

        while window and (now - window[0]) > self.window_seconds:
            window.popleft()

        if len(window) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many login attempts. Try again in {self.window_seconds} seconds.",
            )

        window.append(now)


login_rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60)


def enforce_login_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(f"login:{client_ip}")