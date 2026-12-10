"""Local feature recaps and their curated Workbench screenshots."""
from datetime import date, datetime, timedelta
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from usage_reporting import read


ASSET = re.compile(r'[a-z0-9][a-z0-9-]{0,47}-[a-f0-9]{12}\.(?:webp|png)')
EASTERN = ZoneInfo('America/New_York')


def week_start(day):
    return day - timedelta(days=day.weekday())


def latest(data, today=None):
    today = today or datetime.now(EASTERN).date()
    directory = Path(data) / 'weekly-recaps'
    for path in sorted(directory.glob('????-??-??.json'), reverse=True):
        try:
            week = date.fromisoformat(path.stem)
            if week > week_start(today) or week.weekday():
                continue
            recap = read(path, {})
            cards = recap.get('cards')
            if recap.get('week_of') != path.stem or not isinstance(cards, list) or not 1 <= len(cards) <= 10:
                continue
            if all(isinstance(card, dict)
                   and all(isinstance(card.get(key), str) and card[key].strip()
                           for key in ('title', 'description', 'alt', 'image'))
                   and image_asset(data, card['image']) for card in cards):
                return recap
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return {}


def image_asset(data, name):
    if not isinstance(name, str) or not ASSET.fullmatch(name):
        return None
    path = Path(data) / 'weekly-recaps' / 'images' / name
    if path.is_symlink() or not path.is_file():
        return None
    return path
