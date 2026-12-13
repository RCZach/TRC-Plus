"""Read TRC values for players in the loaded roster without modifying data.

Each player carries the game-value sections plus an optional ``face`` of
0-20 sliders; ``trc.merge_trc_with_scope`` filters those before any preview.
"""

import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .roster import RosterError, validate_roster
from .gameplan import validate_gameplans
from .trc import APOSTROPHES, NAME_ALIASES, import_document, matching_name, normalized_name

EXPORT_URL = 'https://russellcup.xyz/logs/roster/download/'
MAX_EXPORT_BYTES = 128_000_000
SUFFIXES = {'jr', 'sr', 'ii', 'iii', 'iv', 'v'}
MAX_QUERY_NAMES = 6000
MAX_QUERY_BYTES = 512_000


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RosterError('TRC redirected the export request. Download and import the export manually.')


def _query_bodies(names):
    prefix = b'{"names":['
    entries, size = [], len(prefix) + 2
    for name in names:
        entry = json.dumps(name, ensure_ascii=False).encode('utf-8')
        if len(entries) == MAX_QUERY_NAMES or size + len(entry) + 1 > MAX_QUERY_BYTES:
            yield prefix + b','.join(entries) + b']}'
            entries, size = [], len(prefix) + 2
        entries.append(entry)
        size += len(entry) + 1
    if entries:
        yield prefix + b','.join(entries) + b']}'


def fetch_export(names):
    return fetch_export_with_gameplans(names)[0]


def fetch_export_with_gameplans(names):
    """Return (matched TRC players, submitted game plans for their teams)."""
    if not isinstance(names, list) or len(names) > MAX_QUERY_NAMES or any(
        not isinstance(name, str) or not name.strip() or len(name) > 80 for name in names
    ):
        raise RosterError('TRC sync needs a list of loaded player names.')
    unique = list({normalized_name(name): name.strip() for name in names}.values())
    if not unique:
        return validate_roster({'name': 'TRC matched players', 'players': [], 'teams': []}), []
    queries = {normalized_name(query): query for name in unique
               for query in [NAME_ALIASES.get(normalized_name(name), name)]}
    for name in list(queries.values()):
        parts = name.split()
        variants = [name]
        if len(parts) >= 3 and parts[-1].rstrip('.').casefold() in SUFFIXES:
            suffix = parts[-1]
            variants.append(' '.join([*parts[:-1], suffix.rstrip('.') if suffix.endswith('.') else suffix + '.']))
        for variant in variants:
            for spelling in (variant, *(variant.replace("'", mark).replace('’', mark) for mark in APOSTROPHES)):
                if len(spelling) <= 80:
                    queries.setdefault(normalized_name(spelling), spelling)
    try:
        opener = build_opener(NoRedirects())
        remaining = MAX_EXPORT_BYTES
        requested = {matching_name(name) for name in unique}
        roster, gameplans = None, {}
        for body in _query_bodies(queries.values()):
            request = Request(EXPORT_URL, data=body,
                              headers={'Accept': 'application/json', 'Content-Type': 'application/json',
                                       'User-Agent': 'TRACE/0.1'})
            with opener.open(request, timeout=30) as response:
                if response.headers.get_content_type() != 'application/json':
                    raise RosterError('TRC did not return a JSON export. Download and import the export manually.')
                payload = response.read(remaining + 1)
            remaining -= len(payload)
            if remaining < 0:
                raise RosterError('The TRC export must be smaller than 128 MB.')
            parsed = json.loads(payload.decode('utf-8-sig'))
            for plan in validate_gameplans(parsed):
                gameplans.setdefault(plan['team_id'] or plan['team'].casefold(), plan)
            imported = import_document(parsed)
            if any(matching_name(player['name']) not in requested for player in imported['players']):
                raise RosterError('TRC returned players outside the loaded roster request.')
            if roster is None:
                roster = imported
            else:
                roster['players'].extend(imported['players'])
        return validate_roster(roster), list(gameplans.values())
    except RosterError:
        raise
    except HTTPError as error:
        raise RosterError(f'TRC export request failed (HTTP {error.code}). Try again or import a downloaded export.') from error
    except (URLError, OSError) as error:
        raise RosterError('Could not reach TRC. Check your connection and try again, or import a downloaded export.') from error
    except (ValueError, UnicodeError) as error:
        raise RosterError('TRC returned an invalid export. Try again or import a downloaded export.') from error
