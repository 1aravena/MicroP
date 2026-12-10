"""Clientes salientes y transferencias entre el proyecto y servicios gratuitos."""
import json
import os
from pathlib import Path

import httpx
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
from huggingface_hub.errors import EntryNotFoundError


class Drive:
    def __init__(self, url, key):
        self.url = url
        self.key = key

    def request(self, op, **data):
        with httpx.Client(timeout=4, follow_redirects=True) as client:
            response = client.post(self.url, json={"clave": self.key, "op": op, **data})
            response.raise_for_status()
            body = response.json()
        if body.get("ok") is not True:
            raise ValueError("Apps Script rechazó la operación")
        return body.get("data")


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def api(token):
    return HfApi(token=token or False)


def download(repo, path, token, revision=None):
    return Path(hf_hub_download(repo, path, repo_type="dataset", token=token or False,
                                revision=revision, etag_timeout=4))


def read_dataset(repo, token, paths=None):
    hf = api(token)
    revision = hf.repo_info(repo_id=repo, repo_type="dataset", timeout=5).sha
    names = paths if paths is not None else hf.list_repo_files(repo, repo_type="dataset", revision=revision)
    result = []
    for name in names:
        if name.startswith("lecturas/") and name.endswith(".jsonl"):
            with download(repo, name, token, revision).open(encoding="utf-8") as stream:
                result.extend(json.loads(line) for line in stream if line.strip())
    return result


def read_latest(repo, token):
    revision = api(token).repo_info(repo, repo_type="dataset", timeout=5).sha
    rows = []
    for role in ("pi", "pc"):
        try:
            path = download(repo, f"actual/{role}.json", token, revision)
        except EntryNotFoundError:
            continue
        rows.extend(json.loads(path.read_text(encoding="utf-8")))
    return rows


def upload(repo, files, token, message):
    operations = [CommitOperationAdd(path_in_repo=path, path_or_fileobj=content)
                  for path, content in files.items()]
    api(token).create_commit(repo_id=repo, repo_type="dataset", operations=operations, commit_message=message)
