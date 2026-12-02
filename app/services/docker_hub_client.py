import asyncio
import re
from datetime import datetime, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo
import httpx
from dateutil import parser as date_parser

from ..models.docker_hub import DockerHubTagMetadata
from ..core.config import get_settings


ASSIGNMENT_KEYWORDS = {
    "ipfs": ["ipfs"],
    "webscraper": ["scraper", "scrapper", "scrape", "scrap"],
    "dbconnector": ["db-conn", "dbconn", "db_conn", "db-connector", "database", "db"],
    "midterm": ["midterm", "mt-", "mt_", "mid-term", "mt-webauth"],
    "endsem": ["endsem", "es-", "es_", "end-sem", "es_di", "es-di"],
}


def parse_image_string(image_str: str) -> Tuple[str, str, str]:
    """
    Parses a Docker image string into (namespace, repository, tag).
    Examples:
      'ubuntu' -> ('library', 'ubuntu', 'latest')
      'ubuntu:22.04' -> ('library', 'ubuntu', '22.04')
      'ipfs/go-ipfs:v0.12.0' -> ('ipfs', 'go-ipfs', 'v0.12.0')
      'myregistry.com/user/app:1.0' -> ('user', 'app', '1.0')
    """
    cleaned = image_str.strip().strip("'\"")
    # Strip potential registry host if present (e.g., docker.io/library/ubuntu -> library/ubuntu)
    parts = cleaned.split('/')
    if len(parts) > 2 and ('.' in parts[0] or ':' in parts[0] or parts[0] == 'localhost'):
        cleaned = '/'.join(parts[1:])

    # Split tag
    if ':' in cleaned:
        image_part, tag = cleaned.rsplit(':', 1)
    else:
        image_part = cleaned
        tag = 'latest'

    # Split namespace/repo
    if '/' in image_part:
        subparts = image_part.split('/')
        namespace = subparts[0]
        repo = '/'.join(subparts[1:])
    else:
        namespace = 'library'
        repo = image_part

    return namespace.strip(), repo.strip(), tag.strip()


def calculate_lateness(
    last_pushed_str: Optional[str],
    deadline_str: Optional[str],
    display_tz: str = "Asia/Kolkata"
) -> Tuple[Optional[bool], Optional[float]]:
    """
    Computes whether the submission was pushed after deadline, and by how many minutes.
    """
    if not last_pushed_str or not deadline_str:
        return None, None

    try:
        # Parse Docker Hub UTC timestamp
        pushed_dt = date_parser.isoparse(last_pushed_str)
        if pushed_dt.tzinfo is None:
            pushed_dt = pushed_dt.replace(tzinfo=timezone.utc)
        else:
            pushed_dt = pushed_dt.astimezone(timezone.utc)

        # Parse deadline
        deadline_dt = date_parser.parse(deadline_str)
        if deadline_dt.tzinfo is None:
            try:
                local_tz = ZoneInfo(display_tz)
                deadline_dt = deadline_dt.replace(tzinfo=local_tz)
            except Exception:
                deadline_dt = deadline_dt.replace(tzinfo=timezone.utc)
        deadline_dt = deadline_dt.astimezone(timezone.utc)

        delta = (pushed_dt - deadline_dt).total_seconds()
        if delta > 0:
            return True, round(delta / 60.0, 2)
        else:
            return False, 0.0
    except Exception:
        return None, None


class DockerHubClient:
    """
    Asynchronous Docker Hub v2 API client with concurrency control and backoff retries.
    """

    def __init__(self, semaphore_limit: Optional[int] = None, client: Optional[httpx.AsyncClient] = None):
        settings = get_settings()
        limit = semaphore_limit or settings.DOCKER_HUB_RATE_LIMIT_SEMAPHORE
        self.semaphore = asyncio.Semaphore(limit)
        self.client = client
        self.display_tz = settings.DISPLAY_TZ

    async def get_tag_metadata(
        self,
        image_str: str,
        deadline: Optional[str] = None,
        allow_tag_fallback: Optional[bool] = None
    ) -> DockerHubTagMetadata:
        cleaned = image_str.strip().strip("'\"")
        parts = cleaned.split('/')
        if len(parts) > 2 and ('.' in parts[0] or ':' in parts[0] or parts[0] == 'localhost'):
            cleaned = '/'.join(parts[1:])
        has_explicit_tag = ':' in cleaned
        use_fallback = (not has_explicit_tag) if allow_tag_fallback is None else allow_tag_fallback

        namespace, repo, tag = parse_image_string(image_str)
        url = f"https://hub.docker.com/v2/repositories/{namespace}/{repo}/tags/{tag}"

        async with self.semaphore:
            # If client was injected (e.g. In unit tests), use it; otherwise create temporary client
            if self.client:
                return await self._fetch_tag(self.client, namespace, repo, tag, url, deadline, use_fallback)
            else:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    return await self._fetch_tag(client, namespace, repo, tag, url, deadline, use_fallback)

    def _build_metadata_from_tag_obj(
        self,
        namespace: str,
        repo: str,
        tag: str,
        data: dict,
        deadline: Optional[str]
    ) -> DockerHubTagMetadata:
        last_pushed = data.get("last_updated") or data.get("tag_last_pushed")
        digest = data.get("digest")
        size = data.get("full_size")
        images = data.get("images") or []
        if images and isinstance(images, list):
            if not digest:
                digest = images[0].get("digest")
            if not last_pushed:
                last_pushed = images[0].get("last_pushed")
            if not size:
                size = images[0].get("size")

        is_late, lateness_mins = calculate_lateness(last_pushed, deadline, self.display_tz)
        return DockerHubTagMetadata(
            namespace=namespace,
            repository=repo,
            tag=tag,
            exists=True,
            digest=digest,
            size_bytes=size,
            last_pushed=last_pushed,
            is_late=is_late,
            lateness_minutes=lateness_mins,
            error=None
        )

    async def _fetch_latest_available_tag(
        self,
        client: httpx.AsyncClient,
        namespace: str,
        repo: str,
        deadline: Optional[str]
    ) -> Optional[DockerHubTagMetadata]:
        """
        When no explicit tag was provided and ':latest' does not exist (e.g. repos using 'v1.2' or 'v1'),
        fetch the tag list and pick the most recently pushed tag.
        """
        list_url = f"https://hub.docker.com/v2/repositories/{namespace}/{repo}/tags/?page_size=25"
        try:
            resp = await client.get(list_url)
            if resp.status_code != 200:
                return None
            results = resp.json().get("results") or []
            if not results:
                return None

            # Sort newest last_updated / tag_last_pushed first
            results.sort(
                key=lambda t: (t.get("last_updated") or t.get("tag_last_pushed") or ""),
                reverse=True
            )
            chosen = results[0]
            chosen_tag = chosen.get("name") or "latest"
            return self._build_metadata_from_tag_obj(namespace, repo, chosen_tag, chosen, deadline)
        except Exception:
            return None

    async def _fetch_tag(
        self,
        client: httpx.AsyncClient,
        namespace: str,
        repo: str,
        tag: str,
        url: str,
        deadline: Optional[str],
        allow_tag_fallback: bool = False
    ) -> DockerHubTagMetadata:
        max_retries = 3
        backoff = 1.0

        for attempt in range(max_retries):
            try:
                response = await client.get(url)
                if response.status_code == 200:
                    return self._build_metadata_from_tag_obj(
                        namespace, repo, tag, response.json(), deadline
                    )

                elif response.status_code == 404:
                    if allow_tag_fallback:
                        fallback_meta = await self._fetch_latest_available_tag(
                            client, namespace, repo, deadline
                        )
                        if fallback_meta:
                            return fallback_meta
                    return DockerHubTagMetadata(
                        namespace=namespace,
                        repository=repo,
                        tag=tag,
                        exists=False,
                        error="Image tag or repository not found on Docker Hub (404)"
                    )

                elif response.status_code == 429:
                    # Rate limited: wait and retry
                    if attempt < max_retries - 1:
                        await asyncio.sleep(backoff)
                        backoff *= 2.0
                        continue
                    else:
                        return DockerHubTagMetadata(
                            namespace=namespace,
                            repository=repo,
                            tag=tag,
                            exists=False,
                            error="Docker Hub rate limit exceeded (429)"
                        )
                else:
                    return DockerHubTagMetadata(
                        namespace=namespace,
                        repository=repo,
                        tag=tag,
                        exists=False,
                        error=f"Docker Hub API returned status {response.status_code}"
                    )

            except Exception as exc:
                if attempt < max_retries - 1:
                    await asyncio.sleep(backoff)
                    backoff *= 2.0
                    continue
                return DockerHubTagMetadata(
                    namespace=namespace,
                    repository=repo,
                    tag=tag,
                    exists=False,
                    error=f"Network error querying Docker Hub: {str(exc)}"
                )

        return DockerHubTagMetadata(
            namespace=namespace,
            repository=repo,
            tag=tag,
            exists=False,
            error="Failed to query Docker Hub after retries"
        )

    async def find_image_for_assignment(
        self,
        username: str,
        assignment_type: str,
        custom_pattern: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Queries Docker Hub for all repositories under `username`, and finds the one
        matching `assignment_type` (or `custom_pattern`).
        Returns (resolved_image_str, error_message).
        """
        clean_user = username.strip().strip("'\"/")
        if not clean_user:
            return None, "Empty username"

        url = f"https://hub.docker.com/v2/repositories/{clean_user}/?page_size=100"

        async with self.semaphore:
            if self.client:
                return await self._query_user_repos(self.client, clean_user, url, assignment_type, custom_pattern)
            else:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    return await self._query_user_repos(client, clean_user, url, assignment_type, custom_pattern)

    async def _query_user_repos(
        self,
        client: httpx.AsyncClient,
        username: str,
        url: str,
        assignment_type: str,
        custom_pattern: Optional[str]
    ) -> Tuple[Optional[str], Optional[str]]:
        try:
            resp = await client.get(url)
            if resp.status_code == 404:
                return None, f"Docker Hub user '{username}' not found (404)"
            if resp.status_code != 200:
                return None, f"Docker Hub API returned status {resp.status_code} for user '{username}'"

            data = resp.json()
            repos = data.get("results", [])
            if not repos:
                return None, f"No public repositories found for user '{username}'"

            keywords = []
            if custom_pattern and custom_pattern.strip():
                keywords.append(custom_pattern.strip().lower())

            assign_norm = assignment_type.lower().strip()
            preset_keywords = ASSIGNMENT_KEYWORDS.get(assign_norm, [assign_norm])
            for kw in preset_keywords:
                if kw not in keywords:
                    keywords.append(kw)

            candidates = []
            for r in repos:
                repo_name = r.get("name", "")
                r_lower = repo_name.lower()
                last_updated = r.get("last_updated") or ""

                score = 0
                for kw in keywords:
                    is_custom = custom_pattern and kw == custom_pattern.strip().lower()
                    bonus = 50 if is_custom else 0

                    if r_lower == kw:
                        score = max(score, 100 + bonus)
                    elif r_lower.startswith(kw) or r_lower.endswith(kw):
                        score = max(score, 70 + bonus)
                    elif kw in r_lower:
                        score = max(score, 40 + bonus)

                if score > 0:
                    candidates.append((score, last_updated, repo_name))

            if not candidates:
                available = [r.get("name") for r in repos[:6]]
                return None, f"No repository matching '{assignment_type}' found for user '{username}'. (Available: {available})"

            candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
            chosen_repo = candidates[0][2]
            return f"{username}/{chosen_repo}:latest", None

        except Exception as e:
            return None, f"Error fetching repos for '{username}': {str(e)}"
