"""E2E sunucusu: bellek içi depo, tohum sorular yayında, ön yüz /app altında. Yalnız test içindir.

python scripts/e2e_server.py [port]
"""
from __future__ import annotations

import os
import sys

import uvicorn
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.seed import seed_graph
from tymm.store import InMemoryStore

KEY = {"X-Editor-Key": "e2e"}


def publish(c: TestClient, template: str, seed: int) -> None:
    r = c.post("/editor/items", json={"template": template, "seed": seed}, headers=KEY)
    r.raise_for_status()
    iid = r.json()["item_id"]
    for stage, reviewer, to in (("editor", "e", "editor_onayli"), ("alan_uzmani", "u", "yayinda")):
        c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": reviewer, "stage": stage, "decision": "onay"},
               headers=KEY).raise_for_status()
        c.post(f"/editor/items/{iid}/advance", json={"to": to}, headers=KEY).raise_for_status()


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    web = os.path.join(os.path.dirname(__file__), "..", "web", "dist")
    app = create_app(editor_key="e2e", store=InMemoryStore(seed_graph()), web_dir=web, auth=True,
                     auth_secret=b"e2e-secret-e2e-secret", teacher_invite="e2e-davet")
    c = TestClient(app)
    for template in ("frac_add_diff", "eq_two_step"):
        for seed in range(1, 7):
            publish(c, template, seed)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
