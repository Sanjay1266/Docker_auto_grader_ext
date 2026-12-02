import pytest
import httpx
from app.services.docker_hub_client import (
    parse_image_string,
    calculate_lateness,
    DockerHubClient,
)


def test_parse_image_string():
    assert parse_image_string("ubuntu") == ("library", "ubuntu", "latest")
    assert parse_image_string("ubuntu:22.04") == ("library", "ubuntu", "22.04")
    assert parse_image_string("ipfs/go-ipfs:v0.12.0") == ("ipfs", "go-ipfs", "v0.12.0")
    assert parse_image_string("student123/my-app:v1") == ("student123", "my-app", "v1")
    assert parse_image_string("docker.io/library/redis:alpine") == ("library", "redis", "alpine")


def test_calculate_lateness():
    # Pushed 2 hours before deadline
    is_late, mins = calculate_lateness("2026-11-20T10:00:00Z", "2026-11-20T12:00:00Z")
    assert is_late is False
    assert mins == 0.0

    # Pushed 45 minutes after deadline
    is_late, mins = calculate_lateness("2026-11-20T12:45:00Z", "2026-11-20T12:00:00Z")
    assert is_late is True
    assert mins == 45.0

    # Missing deadline or timestamp
    is_late, mins = calculate_lateness(None, "2026-11-20T12:00:00Z")
    assert is_late is None
    assert mins is None


@pytest.mark.asyncio
async def test_docker_hub_client_200_success():
    # Mock transport returning 200 with metadata
    async def mock_handler(request: httpx.Request):
        data = {
            "last_updated": "2026-11-20T10:00:00Z",
            "full_size": 25000000,
            "digest": "sha256:abcd1234efgh5678",
            "images": [
                {
                    "digest": "sha256:abcd1234efgh5678",
                    "size": 25000000,
                    "last_pushed": "2026-11-20T10:00:00Z"
                }
            ]
        }
        return httpx.Response(200, json=data)

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        hub_client = DockerHubClient(client=client)
        meta = await hub_client.get_tag_metadata("ipfs/go-ipfs:v0.12.0", deadline="2026-11-20T12:00:00Z")

        assert meta.exists is True
        assert meta.digest == "sha256:abcd1234efgh5678"
        assert meta.size_bytes == 25000000
        assert meta.is_late is False
        assert meta.lateness_minutes == 0.0


@pytest.mark.asyncio
async def test_docker_hub_client_404_not_found():
    async def mock_handler(request: httpx.Request):
        return httpx.Response(404, json={"detail": "Tag not found"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        hub_client = DockerHubClient(client=client)
        meta = await hub_client.get_tag_metadata("nonexistent/repo:missing")

        assert meta.exists is False
        assert "404" in (meta.error or "")


@pytest.mark.asyncio
async def test_docker_hub_client_429_rate_limit_retry():
    call_count = 0

    async def mock_handler(request: httpx.Request):
        nonlocal call_count
        call_count += 1
        if call_count < 2:
            return httpx.Response(429, json={"detail": "Too Many Requests"})
        return httpx.Response(200, json={"last_updated": "2026-11-20T10:00:00Z", "full_size": 1000})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        hub_client = DockerHubClient(client=client)
        meta = await hub_client.get_tag_metadata("library/ubuntu:latest")

        assert call_count == 2
        assert meta.exists is True


@pytest.mark.asyncio
async def test_find_image_for_assignment():
    async def mock_handler(request: httpx.Request):
        data = {
            "results": [
                {"name": "firstdockerimage", "last_updated": "2026-10-01T10:00:00Z"},
                {"name": "web-scrape-dockerimage", "last_updated": "2026-10-15T12:00:00Z"},
                {"name": "ipfs-dockerimage", "last_updated": "2026-10-20T14:00:00Z"},
                {"name": "mt-webauth", "last_updated": "2026-11-01T09:00:00Z"},
            ]
        }
        return httpx.Response(200, json=data)

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        hub_client = DockerHubClient(client=client)

        # Test IPFS match
        img, err = await hub_client.find_image_for_assignment("testuser", "ipfs")
        assert img == "testuser/ipfs-dockerimage:latest"
        assert err is None

        # Test WebScraper match
        img, err = await hub_client.find_image_for_assignment("testuser", "webscraper")
        assert img == "testuser/web-scrape-dockerimage:latest"
        assert err is None

        # Test Midterm match
        img, err = await hub_client.find_image_for_assignment("testuser", "midterm")
        assert img == "testuser/mt-webauth:latest"
        assert err is None

        # Test custom pattern
        img, err = await hub_client.find_image_for_assignment("testuser", "generic", custom_pattern="firstdockerimage")
        assert img == "testuser/firstdockerimage:latest"
        assert err is None

        # Test unmatched
        img, err = await hub_client.find_image_for_assignment("testuser", "database")
        assert img is None
        assert "No repository matching" in err


@pytest.mark.asyncio
async def test_docker_hub_tagless_fallback_resolves_latest_tag():
    async def mock_handler(request: httpx.Request):
        url_str = str(request.url)
        if url_str.endswith("/tags/latest"):
            return httpx.Response(404, json={"detail": "Tag not found"})
        if "/tags/" in url_str:
            return httpx.Response(200, json={
                "results": [
                    {"name": "v1", "last_updated": "2026-10-01T10:00:00Z", "full_size": 1000},
                    {"name": "v1.2", "last_updated": "2026-10-05T12:00:00Z", "full_size": 1200, "digest": "sha256:v12"},
                ]
            })
        return httpx.Response(404)

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        hub_client = DockerHubClient(client=client)
        meta = await hub_client.get_tag_metadata("adithyans636/midtermeval")
        assert meta.exists is True
        assert meta.tag == "v1.2"
        assert meta.digest == "sha256:v12"
