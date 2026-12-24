"""HTTP access: polite by default, and replayable from a recorded file."""
import json
import time
import urllib.error
import urllib.request


class Live:
    def __init__(self, delay=1.1, timeout=20, retries=2, client_id="thor-docs-check"):
        self.delay, self.timeout, self.retries, self.client_id = delay, timeout, retries, client_id
        self.cache, self.last = {}, 0.0

    def get(self, url):
        url = url.split("#")[0]
        if url not in self.cache:
            self.cache[url] = self._get(url)
        return self.cache[url]

    def _get(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": self.client_id, "x-client-id": self.client_id})
        result = {"status": 0, "body": "", "error": "not tried"}
        for attempt in range(self.retries + 1):
            time.sleep(max(0.0, self.last + self.delay * (attempt + 1) - time.monotonic()))
            self.last = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as reply:
                    return {"status": reply.status, "body": reply.read().decode("utf-8", "replace")}
            except urllib.error.HTTPError as err:
                result = {"status": err.code, "body": err.read().decode("utf-8", "replace")}
                if err.code not in (429, 502, 503, 504):
                    return result
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                result = {"status": 0, "body": "", "error": str(getattr(err, "reason", err))}
        return result


class Replay:
    """Answers from a JSON file written by --record. Unknown URLs are reported, never fetched."""

    def __init__(self, path):
        with open(path, encoding="utf-8") as handle:
            self.cache = json.load(handle)

    def get(self, url):
        return self.cache.get(url.split("#")[0], {"status": 0, "body": "", "error": "not in recording"})


def as_json(reply):
    try:
        return json.loads(reply["body"])
    except ValueError:
        return None
