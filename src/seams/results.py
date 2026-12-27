"""Read the JSON an agent wrote, and write text that can hold what an agent wrote.

An agent can write half of an emoji (a lone \\ud83d). JSON can hold it and UTF-8 cannot, so a plain write_text
empties the file and then stops."""
from __future__ import annotations

import json
import re
from pathlib import Path

from seams import check

# Not U+DC80 to U+DCFF: that is how Python spells a file name that is not UTF-8, and a copy can have one.
_HALF = re.compile("[\ud800-\udc7f\udd00-\udfff]")


def load(path):
    """An agent's result file. Half of an emoji becomes U+FFFD, so it does not reach the registry. Not "?": that is a
    wildcard in a copy's path. Raises ValueError or OSError for a file that cannot be read."""
    try:
        data = check.load(path)
        text = json.dumps(data, ensure_ascii=False)
        return json.loads(_HALF.sub("\ufffd", text)) if _HALF.search(text) else data
    except RecursionError:
        raise ValueError("nested too deeply") from None


def write(path, text):
    """Write `text`, encoded first, so a character UTF-8 cannot hold never leaves an empty file."""
    Path(path).write_bytes(text.encode("utf-8", "backslashreplace"))
