"""Polite HTTP fetching: robots.txt, per-host rate limit, retries, optional headless browser.

Every outcome is counted in `Fetcher.stats` so an empty crawl can be explained instead of failing silently.
"""
import ipaddress
import logging
import socket
import time
from collections import Counter
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger("finder.fetch")


def check_public_url(url: str) -> None:
    """Refuse URLs pointing at this machine or a private network (SSRF protection for user-supplied URLs)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("URL must start with http:// or https://")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80),
                                   proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ValueError("host name could not be resolved")
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("URL points to a private or local address")


class Fetcher:
    def __init__(self, user_agent="InternshipFinderBot/1.0", delay=3.0, timeout=20, respect_robots=True):
        self.delay, self.timeout, self.respect_robots = delay, timeout, respect_robots
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Language": "fr,en;q=0.8,ar;q=0.5"})
        retry = Retry(total=2, backoff_factor=1.5, status_forcelist=(429, 502, 503, 504),
                      allowed_methods=("GET",), respect_retry_after_header=True)
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self._robots = {}
        self._last_hit = {}
        self._pw = None
        self.stats = Counter()   # fetched, failed, non_html, robots_blocked, robots_unreachable
        self.blocked = []        # first few URLs refused by robots.txt
        self.errors = []         # readable reasons, e.g. "https://x/y -> 403 Client Error: Forbidden"

    def _err(self, text: str):
        if len(self.errors) < 500:
            self.errors.append(text[:300])

    # --- robots.txt -------------------------------------------------------
    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = robotparser.RobotFileParser()
            try:
                r = self.session.get(base + "/robots.txt", timeout=self.timeout)
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                elif r.status_code in (404, 410):
                    rp.parse([])            # no robots.txt -> everything allowed
                else:
                    rp.disallow_all = True  # server error -> be conservative
                    self.stats["robots_unreachable"] += 1
                    self._err(f"{base}/robots.txt -> HTTP {r.status_code}")
            except requests.RequestException as e:
                rp.disallow_all = True
                self.stats["robots_unreachable"] += 1
                self._err(f"{base}/robots.txt -> {e}")
            self._robots[base] = rp
        ok = self._robots[base].can_fetch(self.session.headers["User-Agent"], url)
        if not ok:
            self.stats["robots_blocked"] += 1
            self._err(f"{url} -> refused by the site's robots.txt")
            if len(self.blocked) < 10:
                self.blocked.append(url)
        return ok

    def _wait(self, host: str):
        gap = time.monotonic() - self._last_hit.get(host, 0)
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last_hit[host] = time.monotonic()

    def _request(self, url: str, public_only: bool):
        if not public_only:
            return self.session.get(url, timeout=self.timeout)
        for _ in range(4):  # follow redirects by hand so every hop is checked
            check_public_url(url)
            r = self.session.get(url, timeout=self.timeout, allow_redirects=False)
            if r.is_redirect and r.headers.get("Location"):
                url = urljoin(url, r.headers["Location"])
                continue
            return r
        raise requests.TooManyRedirects("too many redirects")

    # --- fetching ----------------------------------------------------------
    def get(self, url: str, render: bool = False, public_only: bool = False, accept_json: bool = False):
        """Return page bytes/str, or None if blocked by robots.txt or on error."""
        if not self.allowed(url):
            log.info("robots.txt disallows or is unreachable for %s", url)
            return None
        self._wait(urlparse(url).netloc)
        try:
            if render:
                html = self._render(url)
            else:
                r = self._request(url, public_only)
                r.raise_for_status()
                ctype = r.headers.get("Content-Type", "html").lower()
                if "html" not in ctype and not (accept_json and "json" in ctype):
                    self.stats["non_html"] += 1
                    self._err(f"{url} -> not a web page")
                    return None
                html = r.content
            self.stats["fetched"] += 1
            return html
        except Exception as e:  # network, HTTP or browser errors: skip this page, keep crawling
            self.stats["failed"] += 1
            self._err(f"{url} -> {e}")
            log.warning("fetch failed %s: %s", url, e)
            return None

    def _render(self, url: str):
        from playwright.sync_api import sync_playwright  # optional dependency
        if self._pw is None:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch()
        page = self._browser.new_page(user_agent=self.session.headers["User-Agent"])
        try:
            page.goto(url, wait_until="networkidle", timeout=int(self.timeout * 1000))
            return page.content()
        finally:
            page.close()

    def close(self):
        if self._pw:
            self._browser.close()
            self._pw.stop()
