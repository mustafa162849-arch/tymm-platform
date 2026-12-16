"""E2E sunucusu: bellek içi depo, tohum sorular yayında, ön yüz /app altında. Yalnız test içindir.

python scripts/e2e_server.py [port]
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import uvicorn

from tymm.api import create_app
from tymm.billing import PayTR, PayTRConfig
from tymm.content.program import program_graph
from tymm.content.seeding import seed_content
from tymm.mail import Mail
from tymm.store import InMemoryStore


class FileMailer:
    """E2E: e-postaları dosyaya yazar (<dizin>/<eposta>.txt); test bağlantıyı oradan okur."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory
        directory.mkdir(parents=True, exist_ok=True)

    def send(self, mail: Mail) -> None:
        name = re.sub(r"[^a-z0-9@.]", "_", mail.to.lower())
        with (self._dir / f"{name}.txt").open("a", encoding="utf-8") as f:
            f.write(f"### {mail.subject}\n{mail.body}\n")


def fake_paytr_post(url: str, data: dict[str, str]) -> dict[str, object]:
    """E2E: PayTR'a gitmez; sipariş kimliğini dosyaya yazar, test bildirimi (callback) bu kimlikle kendisi gönderir."""
    Path(os.environ.get("E2E_PAY_FILE", "/tmp/tymm-e2e-last-oid")).write_text(data["merchant_oid"], encoding="utf-8")
    return {"status": "success", "token": "e2etoken"}


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    web = os.path.join(os.path.dirname(__file__), "..", "web", "dist")
    store = InMemoryStore(program_graph())
    seed_content(store)          # üretimdekiyle aynı taslak katalog
    app = create_app(editor_key="e2e", store=store, web_dir=web, auth=True,
                     auth_secret=b"e2e-secret-e2e-secret", teacher_invite="e2e-davet",
                     mailer=FileMailer(Path(os.environ.get("E2E_MAIL_DIR", "/tmp/tymm-e2e-mail"))),
                     public_url=f"http://127.0.0.1:{port}",
                     paytr=PayTR(PayTRConfig("e2e-mid", "e2e-key", "e2e-salt", test_mode=True), fake_paytr_post), paywall=False,
                     register_limit=10_000)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
