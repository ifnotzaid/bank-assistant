from bank_assistant import limits
from bank_assistant.limits import RateLimiter, client_address


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_per_minute_limit_is_per_client_and_slides():
    clock = Clock()
    rl = RateLimiter(2, 0, 0, clock)
    assert rl.check("a") is None
    clock.now += 30
    assert rl.check("a") is None
    which, wait = rl.check("a")
    assert which == "minute" and 30 <= wait <= 31
    assert rl.check("b") is None
    clock.now += 30
    assert rl.check("a") is None  # the first request is now a minute old
    assert rl.check("a")[0] == "minute"


def test_daily_limits_per_client_and_for_everyone():
    clock = Clock()
    rl = RateLimiter(0, 2, 3, clock)
    assert [rl.check("a"), rl.check("a")] == [None, None]
    assert rl.check("a")[0] == "day"
    assert rl.check("b") is None
    assert rl.check("c")[0] == "total"
    clock.now += limits.DAY
    assert rl.check("a") is None


def test_zero_turns_limits_off():
    rl = RateLimiter(0, 0, 0)
    assert all(rl.check("a") is None for _ in range(500))


def test_client_table_stays_bounded(monkeypatch):
    monkeypatch.setattr(limits, "MAX_CLIENTS", 10)
    rl = RateLimiter(5, 5, 0)
    for i in range(100):
        rl.check(str(i))
    assert len(rl._clients) <= 10


def test_forwarded_header_is_ignored_unless_proxies_are_configured():
    assert client_address("10.0.0.1", "1.2.3.4", 0) == "10.0.0.1"
    # the caller forged "6.6.6.6"; our one proxy appended the real address
    assert client_address("10.0.0.1", "6.6.6.6, 1.2.3.4", 1) == "1.2.3.4"
    assert client_address("10.0.0.1", None, 1) == "10.0.0.1"
