"""OPTIONAL LLM traveller policy. Not used in any reported experiment.

If MAAS_LLM_URL points to an OpenAI-compatible *local* endpoint (e.g. a llama.cpp or vLLM server),
`choose` asks the model to pick one itinerary from a JSON menu; otherwise it falls back to the
deterministic heuristic (lowest quoted generalised cost). No paid API is called by default.
"""
import json, os, urllib.request


def choose(menu, fallback_index=0, timeout=10):
    url = os.environ.get("MAAS_LLM_URL")
    if not url:
        return fallback_index
    prompt = ("You are a traveller agent in Dubai. Pick the itinerary index that minimises "
              "generalised cost subject to your budget. Reply with an integer only.\n" + json.dumps(menu))
    body = json.dumps({"model": os.environ.get("MAAS_LLM_MODEL", "local"),
                       "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
    try:
        req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        out = json.load(urllib.request.urlopen(req, timeout=timeout))
        k = int(out["choices"][0]["message"]["content"].strip().split()[0])
        return k if 0 <= k < len(menu) else fallback_index
    except Exception:
        return fallback_index
