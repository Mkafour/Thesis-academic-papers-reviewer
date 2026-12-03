# Phase UI-1: Simple in-process rate limiter per user and per IP
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Tuple

from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings


@dataclass
class RateLimitBucket:
    """Token bucket for a single key (user_id or IP)."""
    tokens: float
    last_refill: float = field(default_factory=time.monotonic)

    def take(self, rate_per_minute: int, burst: int) -> bool:
        """Try to take one token. Returns True if allowed, False if rate limited."""
        now = time.monotonic()
        # Refill tokens based on elapsed time
        elapsed = now - self.last_refill
        refill = elapsed * (rate_per_minute / 60.0)
        self.tokens = min(burst, self.tokens + refill)
        self.last_refill = now

        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class RateLimiter:
    """
    Simple in-process rate limiter with two buckets per request:
    - Per-user (if authenticated)
    - Per-IP (always)
    Both must allow the request.
    """
    def __init__(
        self,
        user_rate: int = 60,      # requests per minute per user
        user_burst: int = 10,     # burst allowance
        ip_rate: int = 120,       # requests per minute per IP
        ip_burst: int = 20,       # burst allowance
    ):
        self.user_rate = user_rate
        self.user_burst = user_burst
        self.ip_rate = ip_rate
        self.ip_burst = ip_burst
        self._user_buckets: Dict[int, RateLimitBucket] = defaultdict(
            lambda: RateLimitBucket(tokens=user_burst)
        )
        self._ip_buckets: Dict[str, RateLimitBucket] = defaultdict(
            lambda: RateLimitBucket(tokens=ip_burst)
        )

    def _get_client_ip(self, request: Request) -> str:
        # Trust X-Forwarded-For only if behind a known proxy (not in MVP)
        # For local dev, use direct client host
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def check(self, request: Request, user_id: int | None) -> Tuple[bool, str]:
        """
        Check both user and IP buckets. Returns (allowed, reason_if_denied).
        """
        ip = self._get_client_ip(request)
        ip_bucket = self._ip_buckets[ip]
        if not ip_bucket.take(self.ip_rate, self.ip_burst):
            return False, f"IP rate limit exceeded ({ip})"

        if user_id is not None:
            user_bucket = self._user_buckets[user_id]
            if not user_bucket.take(self.user_rate, self.user_burst):
                return False, f"User rate limit exceeded (user_id={user_id})"

        return True, ""


# Global instance (configured via settings later if needed)
rate_limiter = RateLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware that enforces rate limits on all requests except static/health."""

    async def dispatch(self, request: Request, call_next):
        # Skip rate limiting for static files and health check
        if request.url.path.startswith("/static") or request.url.path == "/health":
            return await call_next(request)

        # Get user_id from session if present
        from app.security import get_current_user_id
        user_id = get_current_user_id(request)

        allowed, reason = rate_limiter.check(request, user_id)
        if not allowed:
            # Log the rate limit hit (without sensitive data)
            from app.logging_setup import get_logger
            logger = get_logger("rate_limit")
            logger.warning("Rate limit exceeded", extra={"reason": reason, "path": request.url.path})
            raise HTTPException(status_code=429, detail="Too many requests")

        return await call_next(request)
