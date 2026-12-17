"""Cooperative single-machine JSON transactions for both local frontends."""
from contextlib import contextmanager
import errno
import json
import math
import os
from pathlib import Path
import tempfile
from time import monotonic, sleep

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def _finite(text):
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("本地数据含非标准数值。")
    return number


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("本地数据包含重复的 JSON 字段。请先从备份核对。")
        obj[key] = value
    return obj


def read_list(path, label):
    """Read an atomic snapshot. Never repair or truncate malformed files."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    try:
        data = json.loads(text, parse_constant=_finite, parse_float=_finite, object_pairs_hook=_unique)
        if "\\u" in text:
            # Detect escaped unpaired surrogates before serializing to disk or HTTP.
            json.dumps(data, ensure_ascii=False).encode("utf-8")
    except json.JSONDecodeError as error:
        raise ValueError(f"{label} JSON 解析失败：第 {error.lineno} 行第 {error.colno} 列格式错误。") from None
    except RecursionError:
        raise ValueError(f"{label}的嵌套层数过多。") from None
    if not isinstance(data, list):
        raise ValueError(f"{label}的 JSON 根节点必须是列表。")
    return data


@contextmanager
def transaction(path, thread_lock, timeout=4.0):
    """Lock a stable sibling, not the file whose identity changes at replace.

    Writers must cooperate and use the same local path. Keep the empty lock file
    between writes so two processes can never lock different generations of it.
    """
    end = monotonic() + timeout
    if not thread_lock.acquire(timeout=timeout):
        raise TimeoutError("本地数据正在保存，请稍后重试。")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_name(path.name + ".lock").open("a+b") as stream:
            while True:
                try:
                    if os.name == "nt":
                        stream.seek(0)
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    if monotonic() >= end:
                        raise TimeoutError("本地数据正在保存，请稍后重试。") from None
                    sleep(.025)
            try:
                yield
            finally:
                if os.name == "nt":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_UN)
    finally:
        thread_lock.release()


def replace_list(path: Path, records, *, indent):
    """Call inside transaction. Serialize and sync a sibling before replacement."""
    content = json.dumps(records, ensure_ascii=False, indent=indent, allow_nan=False)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.stem}-", suffix=".tmp", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(5):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                sleep(.01 * 2 ** attempt)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
