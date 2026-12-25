"""Render validated sentence jobs. Window boundaries are absolute microseconds."""
import hashlib
import json
import re
from types import SimpleNamespace

import voice


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def parse_jobs(data):
    record = json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys)
    if (not isinstance(record, dict) or set(record) != {"schema_version", "jobs"}
            or type(record["schema_version"]) is not int or record["schema_version"] != 1):
        raise ValueError("Expected jobs schema_version 1")
    jobs = record["jobs"]
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 1000:
        raise ValueError("Expected 1–1000 jobs")
    ids = set()
    fields = {"id", "text", "model", "voice", "language", "speed"}
    for job in jobs:
        if not isinstance(job, dict) or set(job) - {"window_us", "instruct"} != fields:
            raise ValueError("Unknown or missing job fields")
        key = job["id"]
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key) or key in ids:
            raise ValueError("Expected unique job ids")
        ids.add(key)
        if "window_us" in job:
            window = job["window_us"]
            if (not isinstance(window, list) or len(window) != 2 or any(type(n) is not int for n in window)
                    or not 0 <= window[0] < window[1]):
                raise ValueError("Invalid half-open window_us")
        if not isinstance(job["language"], str):
            raise ValueError("Each job needs a language")
        if "instruct" in job:
            voice.validate_instruct(job["instruct"])
        voice.validate_speech(job["text"], job["model"], job["language"], job["voice"], job["speed"])
    return jobs


def run_batch(jobs_path, out_dir, port=3900, *, strict_voice=False):
    raw = voice.read_input(jobs_path, 20 * 1024 * 1024)
    jobs = parse_jobs(raw)
    digest = hashlib.sha256(raw).hexdigest()
    target = voice.workspace_path(out_dir, new=True)
    target.mkdir(parents=True)
    takes = []
    needs_rewrite = []
    for index, job in enumerate(jobs, 1):
        # Use generated filenames, never job IDs or paths from JSON.
        wav = target / f"take-{index:04d}.wav"
        try:
            result = voice.synthesize(SimpleNamespace(**job, output=wav, port=port,
                                                      backend="voicestudio", strict_voice=strict_voice))
        except Exception as exc:
            # Do not copy arbitrary server errors, narration, or instructions to the failure report.
            voice.publish_json(target / "partial_receipt.json", {
                "schema_version": 1, "status": "partial_failed", "jobs_sha256": digest,
                "failed_index": index, "failed_id": job["id"],
                "reason": exc.detail["reason"] if isinstance(exc, voice.Blocked) else type(exc).__name__,
                "completed_takes": [{k: t[k] for k in ("id", "wav", "sha256")} for t in takes],
            })
            raise
        count, rate = result["sample_count"], result["sample_rate"]
        window = job.get("window_us")
        over = window and count * 1_000_000 > (window[1] - window[0]) * rate
        if over:
            needs_rewrite.append(job["id"])
        takes.append({
            **{key: job[key] for key in ("id", "model", "voice", "language", "speed", "instruct") if key in job},
            "text_hash": hashlib.sha256(job["text"].encode()).hexdigest(),
            "wav": wav.as_posix(), "sha256": result["sha256"], "sample_count": count, "rate": rate,
            "status": "needs_rewrite" if over else "ok",
        })
    path = target / "takes.json"
    voice.publish_json(path, {"schema_version": 1, "jobs_sha256": digest, "takes": takes})
    return {"status": "needs_rewrite" if needs_rewrite else "ok", "needs_rewrite": needs_rewrite,
            "output": path.as_posix(), "count": len(takes)}
