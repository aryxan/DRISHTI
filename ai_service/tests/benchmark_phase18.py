"""Opt-in local GPU comparison. Synthetic incidents only; never calls Render/Neon.

Run from repository root after Ollama is running and models are installed:
python -m ai_service.tests.benchmark_phase18 --models qwen2.5:3b qwen3:4b
"""
import argparse
import asyncio
import json
import statistics
import time

import httpx

from ai_service.config import AIServiceSettings
from ai_service.main import create_app, warmup_ollama_model
from ai_service.ollama_client import OllamaClient
from ai_service.tests.test_phase18_assessment import payload, APPROVED_TEST_ZONE, TEST_AREA


async def benchmark(args):
    scenarios = {
        "brief_loitering": payload(duration_sec=5),
        "extended_loitering": payload(duration_sec=120),
        "zone_intrusion": payload("zone_intrusion", 45),
        "crowd_density": payload("crowd_density", 15, metadata={"track_count": 18}),
        "abandoned_object": payload("abandoned_object", 60),
    }
    for model in args.models:
        cfg = AIServiceSettings(
            _env_file=None, OLLAMA_BASE_URL="http://127.0.0.1:11434",
            OLLAMA_MODEL=model, AI_SYSTEM_PROMPT_VERSION=args.prompt,
            OLLAMA_NUM_CTX=args.context, OLLAMA_NUM_PREDICT=args.predict,
            OLLAMA_TIMEOUT_SECONDS=args.inference_timeout,
            AI_REQUEST_DEADLINE_SECONDS=args.deadline,
            OLLAMA_WARMUP_ON_STARTUP=False, OLLAMA_KEEP_ALIVE="15m",
            AI_MAX_CONCURRENT_INFERENCE=1,
            AI_ZONE_RISK_MAP=APPROVED_TEST_ZONE, AI_ZONE_AREA_SQM_MAP=TEST_AREA,
            AI_LIGHTING_RISK_MAP={},
        )
        client = OllamaClient.from_settings(cfg, num_ctx=cfg.OLLAMA_NUM_CTX,
            num_predict=cfg.OLLAMA_NUM_PREDICT, temperature=cfg.OLLAMA_TEMPERATURE,
            keep_alive=cfg.OLLAMA_KEEP_ALIVE)
        if not await warmup_ollama_model(client, timeout_seconds=60):
            print(json.dumps({"model": model, "status": "warmup_failed_or_model_unavailable"}))
            continue
        app = create_app(settings=cfg, ollama_client=client)
        records = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            for _ in range(args.repeat):
                for name, body in scenarios.items():
                    start = time.perf_counter()
                    r = await api.post("/analyze", json=body)
                    ms = round((time.perf_counter() - start) * 1000, 1)
                    data = r.json()
                    rec = {"scenario": name, "latency_ms": ms, "status": r.status_code,
                        "threat_score": data.get("threat_score"), "human_review_required": data.get("human_review_required"),
                        "reason_codes": data.get("reason_codes", []),
                        "fallback": "AI_NARRATIVE_FALLBACK" in data.get("reason_codes", []),
                        "summary": data.get("summary"), "explanation": data.get("explanation"),
                        "recommended_review": data.get("recommended_review")}
                    records.append(rec)
                    print(json.dumps({"model": model, **rec}))
        successful = [r for r in records if r["status"] == 200 and not r["fallback"]]
        print(json.dumps({"model": model, "prompt": args.prompt, "requests": len(records),
            "live_narratives": len(successful),
            "fallbacks": sum(r["fallback"] for r in records),
            "median_ms": statistics.median(r["latency_ms"] for r in records),
            "max_ms": max(r["latency_ms"] for r in records)}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--models", nargs="+", default=["qwen2.5:3b", "qwen3:4b"])
    p.add_argument("--prompt", default="v1.2", choices=["v1.1", "v1.2"])
    p.add_argument("--repeat", type=int, choices=range(1, 6), default=2)
    p.add_argument("--context", type=int, default=2048)
    p.add_argument("--predict", type=int, default=350)
    p.add_argument("--inference-timeout", type=float, default=4.0)
    p.add_argument("--deadline", type=float, default=4.2)
    asyncio.run(benchmark(p.parse_args()))
