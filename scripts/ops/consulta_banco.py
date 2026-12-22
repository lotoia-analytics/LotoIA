"""Consulta o banco pelo GitHub Actions e mostra o resultado decifrado.

Uso: python scripts/ops/consulta_banco.py "SELECT count(*) FROM imported_contests"
Requer `gh` autenticado como dono do repositorio e `age` instalado.
"""

from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

REPO = "repos/lotoia-analytics/LotoIA"
WORKFLOW = f"{REPO}/actions/workflows/consulta-banco.yml"
WAIT_SECONDS = 300
ARMOR = re.compile(
    r"-----BEGIN AGE ENCRYPTED FILE-----.*?-----END AGE ENCRYPTED FILE-----", re.DOTALL
)
LOG_TIMESTAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ", re.MULTILINE)


def gh(*args: str) -> str:
    return subprocess.run(
        ["gh", "api", *args], capture_output=True, text=True, check=True
    ).stdout


def wait_for_run(query_id: str) -> dict:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        runs = json.loads(gh(f"{WORKFLOW}/runs?event=workflow_dispatch&per_page=20"))
        for run in runs["workflow_runs"]:
            if run["display_title"].endswith(query_id) and run["status"] == "completed":
                return run
        time.sleep(5)
    raise TimeoutError("a consulta nao terminou a tempo")


def extract_armor(log: str) -> str:
    match = ARMOR.search(LOG_TIMESTAMP.sub("", log))
    if not match:
        raise RuntimeError("nenhum resultado no registro da execucao")
    return match.group(0) + "\n"


def query(sql: str) -> dict:
    query_id = uuid.uuid4().hex
    # A chave privada existe so durante esta consulta.
    with tempfile.TemporaryDirectory() as folder:
        key = Path(folder) / "key.txt"
        subprocess.run(["age-keygen", "-o", str(key)], capture_output=True, check=True)
        public = re.search(r"age1[0-9a-z]{58}", key.read_text()).group(0)
        gh(
            "-X", "POST", f"{WORKFLOW}/dispatches", "-f", "ref=main",
            "-f", f"inputs[id]={query_id}",
            "-f", f"inputs[chave_publica]={public}",
            "-f", f"inputs[sql]={sql}",
        )  # fmt: skip
        run = wait_for_run(query_id)
        job = json.loads(gh(f"{REPO}/actions/runs/{run['id']}/jobs"))["jobs"][0]
        armor = extract_armor(gh(f"{REPO}/actions/jobs/{job['id']}/logs"))
        packed = subprocess.run(
            ["age", "-d", "-i", str(key)], input=armor.encode(), capture_output=True, check=True
        ).stdout
    return json.loads(gzip.decompress(packed))


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    result = query(sys.argv[1])
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
