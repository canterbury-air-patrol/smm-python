# smm-client

[![Build Status](https://github.com/canterbury-air-patrol/smm-python/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/canterbury-air-patrol/smm-python/actions/workflows/test.yml)
[![PyPI - Version](https://img.shields.io/pypi/v/smm-client.svg)](https://pypi.org/project/smm-client)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/smm-client.svg)](https://pypi.org/project/smm-client)

Python client library for [Search Management Map (SMM)](https://github.com/canterbury-air-patrol/search-management-map) — a web application for coordinating search and rescue operations.

---

## Table of Contents

- [Installation](#installation)
- [Quick Start](#quick-start)
- [Logging](#logging)
- [Public API](#public-api)
- [Error Handling](#error-handling)
- [Assets](#assets)
- [Missions](#missions)
- [Organizations](#organizations)
- [Searches](#searches)
- [Running tests](#running-tests)
- [Publishing releases](#publishing-releases)
- [License](#license)

---

## Installation

Requires Python 3.10 or newer.

```console
pip install smm-client
```

---

## Quick Start

```python
from smm_client import SMMConnection

smm = SMMConnection(
    url="https://smm.example.com",
    username="your_username",
    password="your_password",
    timeout=10,  # seconds
)
```

### Connection lifetime

Password connections sign in during construction. The client keeps the username
and session cookies and discards the password. To sign in again on an open
connection, supply the password explicitly with `smm.login(password=...)`.

```python
import os

from smm_client import SMMConnection

with SMMConnection("https://smm.example.com", token=os.environ["SMM_TOKEN"]) as smm:
    if smm.verify_connection():
        print(smm.get_current_token()["scope_type"])
```

`verify_connection()` checks the token grant or the authenticated mission list.
It returns `False` for a closed connection, missing session, rejected credentials
or a login redirect. Network and server errors still raise `SMMRequestError`.

Leaving a `with` block or calling `close()` clears local cookies and authentication
and closes the HTTP session. To end a password session on the server too, call
`logout()` before leaving the block. It closes locally even if the server request
fails. For token connections, both methods discard the token locally without
revoking it. Cleanup is safe to repeat. Create a new connection after closing.

### Network timeouts and retries

All requests, including login, use a 30-second timeout by default. Pass a
positive, finite number of seconds as `timeout` for one connection. Set
`SMMConnection.default_timeout = 15` before creating connections to change
the application default. Existing connections keep their original value.

The timeout applies separately to establishing the connection and waiting
between reads. A whole operation can take longer. Catch `SMMTimeoutError`
for timeouts or `SMMRequestError` for other request failures, including DNS
and connection errors. The original exception is available as `__cause__`.

For GET requests that return HTTP 502, 503 or 504, the client retries up to
three times. The first retry is immediate, followed by waits of one and two
seconds. This schedule ignores `Retry-After`. Each attempt has its own timeout.
If the last response is still an HTTP error, the client raises `SMMGetHTTPError`.

The client does not retry POST, PATCH or DELETE requests, timeouts, or connection
failures. If a write times out, check the server state before repeating it.

### API tokens

Create a token under **API tokens** in SMM and store its secret in the
`SMM_TOKEN` environment variable. Pass the raw secret without a Bearer prefix.

```python
import os

from smm_client import SMMConnection

smm = SMMConnection("https://smm.example.com", token=os.environ["SMM_TOKEN"])
grant = smm.get_current_token()
print(grant["scope_type"], grant["expires"])
```

The client sends an `Authorization: Bearer` header and skips session login
and CSRF checks. The server validates the token on the first request.
`get_current_token()` is optional and works with write-only tokens too.
It raises `SMMGetHTTPError` for invalid, expired or revoked credentials.
Combining a token with a username or password raises `ValueError`.

Access depends on the token's scope, permissions and owner's current roles.
Creating an organization or mission and listing missions require password login.
User and asset creation and catalog updates use the public SMM endpoints below.
Servers must provide these routes. The client never retries a write through Django admin.

| Creation method | POST endpoint |
| --- | --- |
| `create_user` | `/api/users/` |
| `create_asset` | `/assets/` |
| `create_asset_type` | `/assets/types/` |
| `create_asset_status_value` | `/assets/status/values/` |
| `create_mission_asset_status_value` | `/mission/asset/status/values/` |
| `create_organization` | `/organization/` |

Creating a user or choosing another asset owner requires a superuser. See the [SMM endpoint reference](https://github.com/canterbury-air-patrol/search-management-map/blob/main/docs/token-endpoints.md)
for supported operations.

---

## Logging

The client uses Python's `smm_client` logger. It installs a `NullHandler`
and leaves output and filtering to your application. If your application
already configures logging, skip `basicConfig()`.

```python
import logging

logging.basicConfig()
client_log = logging.getLogger("smm_client")
client_log.setLevel(logging.INFO)
```

| Level | Events |
| --- | --- |
| `DEBUG` | HTTP method before sending and status code on response |
| `INFO` | Successful password login and mission creation |
| `ERROR` | HTTP and transport failures, missing authentication cookies, invalid responses and parsing errors |

Set `client_log.disabled = True` to silence only this client. Set it back to
`False` to resume logging. The client omits URLs, headers, cookies, bodies,
mission details and exception text from its records. HTTP exceptions expose
a `status_code` when available. Full tracebacks, chained Requests exceptions,
response objects, URL attributes and third-party HTTP debug logs can contain
sensitive data.

---

## Public API

The 1.0 compatibility target covers the public client classes and their method
signatures. The [signature baseline](tests/public_api.txt) is checked by pytest.
Review changes to this file for compatibility before accepting them.
Import `SMMConnection` and `SMMPoint` from `smm_client`. Resource
classes live in `assets`, `missions`, `organizations`, `geometry` and `search`.
Exceptions live in `smm_client.types`. Names beginning with an underscore are
internal. The current package remains a pre-1.0 release.

| Operation | Return value |
| --- | --- |
| Connection GET, POST, PATCH and DELETE helpers | A Requests `Response`. `get_json()` returns the decoded JSON value. |
| Resource creation and get-or-create helpers | A resource object. A mission needs a redirect, Location header or JSON ID to identify the result. |
| Mission membership additions | A mission member or mission organization object |
| Permission setters, search queue and completion | A boolean based on the final 2xx status. A login redirect or unresolved redirect returns `False`. Response wording is ignored. |
| Mission waypoint, line and polygon creation | A geometry object, or `None` for HTTP 204 |
| Search creation from geometry | An integer search ID, or `None` for HTTP 204 |
| Mission asset listing | A list of dictionaries with `id`, `name`, type details and optional status |
| Asset data, mission context and current token inspection | A dictionary |
| Other updates and removals | `None`, except position updates and search start, which can return data as described below |

HTTP 4xx and 5xx responses raise exceptions even for boolean methods. Do not
repeat a write solely because a successful response contained no result.

---

## Error Handling

Authentication and request exceptions inherit from `SMMError`. Invalid arguments can raise `ValueError`.

```
SMMError
├── SMMAuthenticationError
│   ├── SMMCSRFTokenError       # server did not return a CSRF cookie
│   └── SMMLoginNoSessionError  # credentials rejected (no session cookie)
└── SMMRequestError
    ├── SMMTimeoutError         # connect or read timeout
    ├── SMMGetHTTPError         # HTTP error on a GET
    ├── SMMPostHTTPError        # HTTP error on a POST
    ├── SMMPatchHTTPError      # HTTP error on a PATCH
    ├── SMMPatchCSRFError      # PATCH attempted without a CSRF token
    ├── SMMDeleteHTTPError      # HTTP error on a DELETE
    ├── SMMPostCSRFError        # POST attempted without a CSRF token
    ├── SMMDeleteCSRFError      # DELETE attempted without a CSRF token
    ├── SMMJSONDecodeError      # response body was not valid JSON
    ├── SMMMissingKeyError      # expected key absent from JSON response
    ├── SMMUnexpectedRedirectError  # resource creation redirect had unexpected URL
    ├── SMMParseError           # could not parse a creation response
    └── SMMMalformedDataError   # server returned structurally invalid data
```

```python
from smm_client import SMMConnection
from smm_client.types import SMMError, SMMAuthenticationError, SMMRequestError

try:
    smm = SMMConnection(url="https://smm.example.com", username="u", password="p")
except SMMAuthenticationError as e:
    print(f"Login failed: {e}")
except SMMRequestError as e:
    print(f"Network or server error: {e}")
except SMMError as e:
    print(f"Unexpected SMM error: {e}")
```

`LatitudeError` and `LongitudeError` (both `ValueError` subclasses) are raised by `SMMPoint` when coordinates are out of range.

### Empty results and malformed data

Collection methods return `[]` for an empty list. A missing collection key raises
`SMMMissingKeyError`. An invalid container or an incomplete record raises
`SMMMalformedDataError`. For example, `{"external_references": []}` is valid,
but `{"external_references": [{}]}` is missing the reference fields.

| Method | When a successful response returns `None` |
| --- | --- |
| `asset.get_status()`, `asset.get_command()` | An empty object, including an empty nested command |
| `asset.set_position(...)` | No command was returned (`{}`, `Continue` or HTTP 204) |
| `asset.get_next_search(...)` | An empty object, a root-only `object_url` of `/` or HTTP 204 |
| `SMMMission.get_mission_for_asset(asset)` | Both mission ID and name are absent |
| `search.get_data()`, `search.begin(asset)` | An empty object or an empty `features` list. Beginning a search also accepts `Unavailable` or HTTP 204. |

HTTP failures still raise the method-specific HTTP exception, including a
404 when looking for a search. Invalid JSON in these operations raises
`SMMJSONDecodeError`. Invalid creation redirects raise
`SMMUnexpectedRedirectError`. An invalid JSON resource or geometry creation
response raises `SMMParseError`. Mission creation can return `None` for a
bodyless 201, 202 or 204 without an identifying redirect or Location header.

---

## Assets

### Listing and creating assets

```python
# List all assets visible to the authenticated user
assets = smm.get_assets()
for asset in assets:
    print(asset)  # "Heli-1 (42)"

# List available asset types
asset_types = smm.get_asset_types()

# Get or create an asset type
asset_type = smm.get_or_create_asset_type("Helicopter", "Rotary-wing aircraft")

# Create a user and an asset (requires a superuser)
user = smm.create_user("pilot1", "password123")
asset = smm.create_asset(user, "Heli-1", asset_type)
```

### Asset status

```python
# Read current status
status = asset.get_status()
if status:
    print(status)  # "Status of Heli-1 is 'Active' since 2025-01-01: On site"

# Retrieve available status values, then set one
status_values = smm.get_asset_status_values()
active_sv = smm.get_or_create_asset_status_value("Active", "Asset is operational", inop=False)
asset.set_status(str(active_sv.id), "On site and searching")
```

### Asset position

```python
from smm_client import SMMPoint

asset.set_position(
    lat=-43.5321,
    lon=172.6362,
    fix=1,       # GPS fix quality (0 = no fix, 1 = fix)
    alt=100,     # altitude in metres
    heading=90,  # degrees
)
```

### Asset commands

```python
command = asset.get_command()
if command:
    print(command)  # "Command 'RTB' issued to Heli-1 at 2025-01-01: Return to base"
```

---

## Missions

Adding a member uses `POST /mission/{id}/users/` with a numeric user ID.
Member permissions require JSON `PATCH /mission/{id}/users/{user_id}/`.
Closing a mission requires `POST /mission/{id}/close/`. Removing an asset
requires `DELETE /mission/{id}/assets/{asset_id}/`. Upgrade older SMM servers
before using these methods. Both return `None` on success and raise
`SMMPostHTTPError` or `SMMDeleteHTTPError`, respectively, on HTTP failure
or a redirect to login.

### Listing and creating missions

```python
# All missions the user belongs to
missions = smm.get_missions()

# Only active missions
active_missions = smm.get_missions(only="active")

# Create a new mission
mission = smm.create_mission("Search for Missing Hiker", "North Woods area")
if mission is None:
    raise RuntimeError("Check the mission list before continuing")

# Find the current mission for an asset
current = mission.get_mission_for_asset(asset)
```

### Mission members and organizations

```python
# Add a user as a mission member
member = mission.add_member(user)
member.set_is_admin(value=True)
member.set_can_add_users(value=True)

# Add an organization to the mission
org = smm.get_or_create_organization("Canterbury Air Patrol")
mission_org = mission.add_organization(org)
mission_org.set_can_add_organizations(value=False)

# List current organizations in the mission
mission_orgs = mission.get_organizations()
```

### Mission assets

```python
mission.add_asset(asset)

# List active assets (pass include="removed" to see historical)
for row in mission.assets():
    print(row["id"], row["name"])

# Set a mission-scoped asset status
msv = smm.get_or_create_mission_asset_status_value("Tasked", "Asset has been given a task")
mission.set_asset_status(asset, msv, notes="Searching grid A3")

# Issue a command to an asset
mission.set_asset_command(asset, command="Search", reason="Assigned to grid A3")

# When the assignment ends
mission.remove_asset(asset)
```

### Mission geometry

```python
from smm_client import SMMPoint

# Waypoint (point of interest)
poi = mission.add_waypoint(SMMPoint(-43.5, 172.6), label="LKP")

# Line
line = mission.add_line(
    [SMMPoint(-43.50, 172.60), SMMPoint(-43.51, 172.61)],
    label="Route A",
)

# Polygon
polygon = mission.add_polygon(
    [SMMPoint(-43.50, 172.60), SMMPoint(-43.51, 172.60), SMMPoint(-43.51, 172.61)],
    label="Search Area",
)
```

### External references

```python
refs = mission.get_external_references()

mission.add_external_reference(
    name="Incident Report",
    code="IR-2025-001",
    url="https://example.com/ir/2025/001",
    notes="Filed by coordinating agency",
)

refs[0].update(name="Updated Report", code="IR-2025-001-A", url=None, notes=None)
refs[0].delete()
```

### Closing a mission

```python
mission.close()
```

---

## Organizations

```python
# List organizations the user belongs to
my_orgs = smm.get_organizations()

# List all organizations on the server
all_orgs = smm.get_organizations(all_orgs=True)

# Get or create
org = smm.get_or_create_organization("Canterbury Air Patrol")

# Members
members = org.get_members()
org.add_member(user, role="M")   # role: "M" (member) or "A" (admin)
org.remove_member(user)

# Assets
org_assets = org.get_assets()
org.add_asset(asset)
org.remove_asset(asset)
```

---

## Searches

Searches are typically obtained via `asset.get_next_search()` or created from geometry objects.

```python
# Find the nearest search for an asset
search = asset.get_next_search(lat=-43.5321, lon=172.6362)

if search:
    # Queue for this specific asset (or pass None to queue for the asset type)
    if not search.queue(asset):
        raise RuntimeError("Check your session before starting the search")

    # Begin the search; returns SMMSearchData with coords and properties
    data = search.begin(asset)
    if data:
        print(data.geometry_type, data.coords)

    # Once the search has been completed
    if not search.finished(asset):
        raise RuntimeError("Search completion was not confirmed")

# Create searches from geometry
asset_type = smm.get_or_create_asset_type("Helicopter", "Rotary-wing")

if poi:
    poi.create_sector_search(sweep_width=100, asset_type=asset_type)
    poi.create_expanding_box_search(sweep_width=100, asset_type=asset_type, iterations=3)

if line:
    line.create_shoreline_search(sweep_width=50, asset_type=asset_type)
    line.create_trackline_search(sweep_width=50, asset_type=asset_type)
    line.create_creepingline_search(sweep_width=50, asset_type=asset_type, width=500)

if polygon:
    polygon.create_creepingline_search(sweep_width=50, asset_type=asset_type)
```

### Search geometry

Both `search.get_data()` and `search.begin(asset)` return `SMMSearchData`
when a feature is available. Its `geometry_type` is the GeoJSON type.
Its `coords` is always a flat list of `SMMPoint` objects in source order.
GeoJSON positions use longitude first. Access latitude and longitude on
each point as `point.lat` and `point.lng`.

| Geometry type | Contents of `coords` |
| --- | --- |
| `Point` | One point |
| `MultiPoint`, `LineString` | All positions in order |
| `MultiLineString` | Each line in turn |
| `Polygon` | The exterior ring followed by any holes, including closing points |
| `MultiPolygon` | The rings of each polygon in turn |

Use `raw_geometry` to keep lines, rings and polygons separate or read altitude.
Drawing a single path through the flat list can join unrelated parts.

```python
data = search.get_data()
if data and data.geometry_type == "Polygon":
    exterior, *holes = data.raw_geometry["coordinates"]
    print(len(holes), "holes")
```

Missing or unsupported types (including `GeometryCollection`), empty or
incorrectly nested coordinates, invalid positions and unclosed rings raise
`SMMMalformedDataError`. An empty feature list still returns `None`.

---

## Running tests

To test the local source and run the quality checks in an existing project virtual environment, use the following commands.

```bash
venv/bin/python -m pip install -r requirements.txt
venv/bin/python -m pytest --cov --cov-report=term-missing
./check-code.sh
venv/bin/hatch run types:check
```

The suite mocks SMM HTTP requests, so it needs no server or credentials.
On pull requests and pushes to `main`, CI builds and installs the package on
Python 3.10 through 3.14. Each version runs the suite against the installed
wheel and must reach 85% combined statement and branch coverage of `smm_client`.
Formatting, linting and mypy then run on Python 3.12.

For a focused run without the coverage threshold, use
`venv/bin/python -m pytest tests/test_assets.py`.

## Publishing releases

Before the first release, configure a [PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)
for the existing `smm-client` project. Use these settings.

| Field | Value |
| --- | --- |
| GitHub owner | `canterbury-air-patrol` |
| Repository | `smm-python` |
| Workflow filename | `publish.yml` |
| Environment | `pypi` |

Restrict the GitHub `pypi` environment to release tags and configure any required
reviewers before publishing. No PyPI API token is needed.

Update `__version__` in `src/smm_client/__about__.py` and the changelog before
tagging a release. Pushing a numeric `MAJOR.MINOR.PATCH` tag without a `v`
prefix starts the release workflow. The tag must match the installed package
version. Once all tests and quality checks pass, the publish job uploads the
exact wheel and source archive from the Python 3.12 job.

## License

`smm-client` is distributed under the terms of the [MIT](https://spdx.org/licenses/MIT.html) license.
