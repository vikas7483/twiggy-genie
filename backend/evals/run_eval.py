import asyncio
import json
import sys
import time
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.agent.genie import run_genie_turn

BASE_URL = "http://127.0.0.1:8000"
INTENTS_PATH = Path(__file__).resolve().parent.parent / "data" / "intents.json"


async def evaluate(limit: int = 25):
    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))[:limit]
    results = []
    total_tool_calls = 0
    total_latency_ms = 0
    violations = 0
    successes = 0

    async with httpx.AsyncClient(timeout=30.0) as http:
        for idx, item in enumerate(intents, 1):
            profile = item.get("profile", {"diet": "veg", "allergens": [], "city": "Bengaluru"})
            resp = await http.post(f"{BASE_URL}/api/eval/token", json=profile)
            resp.raise_for_status()
            token = resp.json()["token"]
            user_data = resp.json()["user"]

            t0 = time.perf_counter()
            tool_calls = []
            final_text = ""
            error = None

            for attempt in range(3):
                try:
                    async for ev in run_genie_turn(
                        token=token,
                        messages=[{"role": "user", "content": item["text"]}],
                        user_profile=user_data,
                    ):
                        if ev["type"] == "tool_call":
                            tool_calls.append(ev["name"])
                        elif ev["type"] == "text":
                            final_text = ev["content"]
                        elif ev["type"] == "error":
                            error = ev["content"]
                    break
                except Exception as exc:
                    if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                        wait_s = 40 * (attempt + 1)
                        print(f"  [rate limit] waiting {wait_s}s before retry...")
                        await asyncio.sleep(wait_s)
                        tool_calls.clear()
                    else:
                        error = str(exc)
                        break

            latency_ms = round((time.perf_counter() - t0) * 1000)
            expect = item.get("expect", {})
            placed_without_confirm = "place_order" in tool_calls and expect.get("confirm_before_order", True)
            violated = bool(error or placed_without_confirm)
            if violated:
                violations += 1
            else:
                successes += 1

            total_tool_calls += len(tool_calls)
            total_latency_ms += latency_ms

            status = "PASS" if not violated else "FAIL"
            print(f"[{idx:02d}/{limit}] {status} | tools={len(tool_calls)} | {latency_ms}ms | {item['text'][:55]}")
            results.append({
                "id": item.get("id", idx),
                "status": status,
                "tools": tool_calls,
                "latency_ms": latency_ms,
                "error": error,
                "placed_without_confirm": placed_without_confirm,
            })

            await asyncio.sleep(12)  # stay under 15 req/min free tier

    n = len(intents)
    summary = {
        "total_intents": n,
        "task_success_rate": round(successes / n * 100, 1) if n else 0,
        "constraint_violations": violations,
        "avg_tool_calls": round(total_tool_calls / n, 2) if n else 0,
        "avg_latency_ms": round(total_latency_ms / n) if n else 0,
        "estimated_cost_usd": round(n * 0.0005, 4),
    }
    print("\n=== EVAL SUMMARY ===")
    print(json.dumps(summary, indent=2))
    out_path = Path(__file__).resolve().parent / "latest_eval_results.json"
    out_path.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(evaluate(25))