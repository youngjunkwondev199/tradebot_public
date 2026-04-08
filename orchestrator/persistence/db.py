"""State persistence layer — S3 JSON (or local JSON for development).

Set USE_LOCAL_STATE=true to use a local JSON file instead of S3.
Set S3_BUCKET to the bucket name (default: my-trading-state).
"""

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

USE_LOCAL = os.environ.get("USE_LOCAL_STATE", "false").lower() == "true"
S3_BUCKET = os.environ.get("S3_BUCKET", "my-trading-state")
S3_KEY = "state.json"
LOCAL_STATE_FILE = Path(os.environ.get("LOCAL_STATE_FILE", "state.json"))


def _empty_state() -> dict:
    return {
        "equity": {},           # {str(paper_mode_int): float}
        "positions": {},        # {"{symbol}__{strategy}__{pm}": dict}
        "pending_orders": {},   # {"{symbol}__{strategy}__{pm}": dict}
        "strategy_state": {},   # {"{symbol}__{strategy}__{key}__{pm}": str}
        "equity_snapshots": [], # list of dicts
        "closed_trades": [],    # list of dicts
    }


_state: dict = {}


def _s3_client():
    import boto3
    return boto3.client("s3")


def load_state() -> dict:
    global _state
    if USE_LOCAL:
        if LOCAL_STATE_FILE.exists():
            _state = json.loads(LOCAL_STATE_FILE.read_text())
            logger.info("Loaded state from %s", LOCAL_STATE_FILE)
        else:
            _state = _empty_state()
            logger.info("No local state file found, starting fresh")
    else:
        s3 = _s3_client()
        try:
            obj = s3.get_object(Bucket=S3_BUCKET, Key=S3_KEY)
            _state = json.loads(obj["Body"].read())
            logger.info("Loaded state from s3://%s/%s", S3_BUCKET, S3_KEY)
        except s3.exceptions.NoSuchKey:
            _state = _empty_state()
            logger.info("No S3 state found, starting fresh")

    # Ensure all keys exist (forward-compatibility for old state files)
    for key, default in _empty_state().items():
        _state.setdefault(key, default)

    return _state


def save_state() -> None:
    payload = json.dumps(_state, ensure_ascii=False, indent=2)
    if USE_LOCAL:
        LOCAL_STATE_FILE.write_text(payload)
        logger.debug("Saved state to %s", LOCAL_STATE_FILE)
    else:
        _s3_client().put_object(Bucket=S3_BUCKET, Key=S3_KEY, Body=payload)
        logger.debug("Saved state to s3://%s/%s", S3_BUCKET, S3_KEY)


def get_state() -> dict:
    """Return the in-memory state dict (mutable — callers modify it directly)."""
    return _state


def init_db() -> None:
    """Load state on startup (drop-in replacement for SQLite init_db)."""
    load_state()
