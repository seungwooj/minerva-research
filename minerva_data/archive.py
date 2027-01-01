"""Each committed page doubles as its restart checkpoint."""

from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path

from .alpaca import decode


def pages(db, directory: Path, kind, params, fetch):
    directory.mkdir(parents=True, exist_ok=True)
    groups, manifest, seen = {}, [], set()
    query = params.copy()
    for number in range(1, 1001):
        path = directory / f"{number:04}.parquet"
        request = json.dumps(query, sort_keys=True)
        if path.exists():
            saved, timestamp, raw, digest = db.execute(
                "SELECT request, fetched, payload, digest FROM read_parquet(?)", [str(path)]
            ).fetchall()[0]
            if saved != request or sha256(raw).hexdigest() != digest:
                raise ValueError("Raw page integrity or request mismatch")
            rows, token = decode(kind, raw)
        else:
            if fetch is None:
                raise RuntimeError("Offline archive incomplete")
            raw = fetch(kind, query.copy())
            rows, token = decode(kind, raw)
            timestamp = datetime.now(UTC)
            digest = sha256(raw).hexdigest()
            tmp = path.with_suffix(".tmp")
            db.sql("SELECT ? AS request, ? AS fetched, ? AS payload, ? AS digest",
                   params=[request, timestamp, raw, digest]).write_parquet(str(tmp))
            tmp.replace(path)
        manifest.append(dict(page=number, fetched=timestamp.astimezone(UTC).isoformat(), sha256=digest,
                             rows=sum(map(len, rows.values()))))
        for key, records in rows.items():
            groups.setdefault(key, []).extend(records)
        if token is None:
            return groups, manifest
        if token in seen:
            raise ValueError("Repeated pagination token")
        seen.add(token)
        query["page_token"] = token
    raise ValueError("Exceeded D04 page budget")
