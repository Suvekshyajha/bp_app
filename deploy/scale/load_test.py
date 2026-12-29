"""How much the backend can take: the same load on one or more orchestrators, with or without Redis.

    backend/.venv/Scripts/python.exe deploy/scale/load_test.py --copies 1 --redis off
    backend/.venv/Scripts/python.exe deploy/scale/load_test.py --copies 2 --redis on

It starts everything itself and removes it again (stack.py). Postgres itself
counts the statements (pg_stat_statements), so the code under test does not know that it is measured.

Other work on the computer changes the times. Compare runs made one after the other; the statements per request do
not depend on the computer.
"""

import argparse
import asyncio
import json
import multiprocessing
import statistics
import time
from pathlib import Path

from stack import ORCHESTRATOR, Stack, sql

USERS = 100
ROUTES = ("/api/me", "/api/spaces")


def statements() -> int:
    return int(sql("SELECT coalesce(sum(calls), 0) FROM pg_stat_statements WHERE query !~* '^(begin|commit|rollback)'"))


async def _ask(ports: list[int], tokens: list[str], route: str, at_once: int, until: float) -> list[tuple[float, int]]:
    import httpx

    found = []

    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=at_once)) as client:
        async def one(number: int) -> None:
            turn = number

            while time.time() < until:
                turn += 1
                started = time.perf_counter()
                reply = await client.get(
                    f"http://127.0.0.1:{ports[turn % len(ports)]}{route}",
                    headers={"Cookie": f"session_id={tokens[turn * 7 % len(tokens)]}"},
                )
                found.append((time.perf_counter() - started, reply.status_code))

        await asyncio.gather(*(one(number) for number in range(at_once)))

    return found


def _client(work: tuple) -> list:
    return asyncio.run(_ask(*work))


def load(pool, clients: int, ports, tokens, route: str, at_once: int, seconds: float) -> dict:
    before, started = statements(), time.time()
    work = (ports, tokens, route, at_once // clients, time.time() + seconds)
    found = [one for part in pool.map(_client, [work] * clients) for one in part]
    took, asked = time.time() - started, statements() - before
    times = sorted(one[0] * 1000 for one in found)

    return {
        "route": route, "requests": len(found), "failed": sum(one[1] != 200 for one in found),
        "per_second": round(len(found) / took), "median_ms": round(statistics.median(times), 1),
        "slowest_5_percent_ms": round(times[int(len(times) * 0.95)], 1), "statements_per_request": round(asked / len(found), 2),
    }


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--copies", type=int, default=1)
    options.add_argument("--redis", choices=("on", "off"), default="off")
    options.add_argument("--seconds", type=float, default=10)
    options.add_argument("--at-once", type=int, default=32)
    options.add_argument("--code", type=Path, default=ORCHESTRATOR, help="another copy of backend/orchestrator to measure")
    chosen = options.parse_args()

    with Stack(chosen.copies, chosen.redis == "on", USERS, chosen.code, API_IP_LIMIT="100000000", SPACES_RATE_LIMIT="100000000") as stack:
        print(f"orchestrators: {chosen.copies}, Redis: {chosen.redis}, {chosen.at_once} requests at once")
        clients = 4

        with multiprocessing.Pool(clients) as pool:
            for route in ROUTES:
                load(pool, clients, stack.ports, stack.tokens, route, chosen.at_once, 2)  # warm up
                print(json.dumps(load(pool, clients, stack.ports, stack.tokens, route, chosen.at_once, chosen.seconds)))


if __name__ == "__main__":
    main()
