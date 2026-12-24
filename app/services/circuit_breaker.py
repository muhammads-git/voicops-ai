# --- circuit_breaker: prevents cascading failures from slow/unavailable APIs ---

import time
import logging
import asyncio

logger = logging.getLogger(__name__)


class ShortCircuit(Exception):
    """Raised when the circuit breaker is open and rejecting requests.
        That is when short circuit has happened... haha"""
    pass


class CircuitBreaker:
    """
    Simple counter-based circuit breaker for async functions.

    States:
      - closed:    normal operation, requests pass through
      - open:      rejecting all requests (service is considered down)
      - half-open: testing with one request to see if service recovered

    Transitions:
      closed -> open:      after `failure_threshold` consecutive failures
      open -> half-open:   after `cooldown_seconds` elapse
      half-open -> closed: on success
      half-open -> open:   on failure
    """

    def __init__(self, failure_threshold: int = 5, cooldown_seconds: int = 30):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.failure_count = 0
        self.last_failure_time = 0.0
        self.half_open_request_in_progress = False
        self.lock = asyncio.Lock()
        self.state = "closed"

    def record_success(self):
        """Reset failure tracking on success."""
        """ What if instead of direct taking failure count to one, we decrement 1 each time, until it reaches 0
            then just directly update state to closed """
        self.failure_count = 0
        self.state = "closed"

    def record_failure(self):
        """Track a failure and open the circuit if threshold is hit."""
        self.failure_count += 1
        self.last_failure_time = time.time()
        if self.failure_count >= self.failure_threshold:
            self.state = "open"
            logger.warning(
                f"Circuit breaker opened after {self.failure_count} consecutive failures. "
                f"Will retry in {self.cooldown_seconds}s."
            )

    async def call(self, func, *args, **kwargs):
        """
        Call an async function through the circuit breaker.
        Raises ShortCircuit if the circuit is open. 
        """
        if self.state == "open":
            elapsed = time.time() - self.last_failure_time
            if elapsed > self.cooldown_seconds:
                self.state = "half-open"
                logger.info("Circuit breaker transitioning to half-open — testing with one request")
            else:
                raise ShortCircuit("Service temporarily unavailable (circuit breaker open)")
        if self.state == "half-open":
            """ check state
                acquire lock and release lock.
            """
            async with self.lock: # acquires the lock......
                if self.half_open_request_in_progress:
                    ShortCircuit("Probe is already reserved....")
                self.half_open_request_in_progress = True
            # lock automatically released when the thread comes outside the blockk
            # call the api outside the block.... why?
            try:
                result = await func(*args,**kwargs)
                self.record_success()
                return result
            except Exception as e:
                self.record_failure()
                raise 
            finally:   # must run blockkkk.
                # probe transitions to false
                self.half_open_request_in_progress=False
        # if circuit is open....    
        try:
            result = await func(*args, **kwargs)
            self.record_success()
            return result
        except Exception as e:
            self.record_failure()
            raise
