"""Optimization progress — background logging only (no dialog).

All optimization events are written to the plugin log.  The previous live
dialog was intrusive and cluttered the screen during batch transfers.
"""

from .log import add_log
from .optimizer import _human


def _summary_lines(payload):
    books = payload.get('books', [])
    total_orig = sum(b['orig_size'] for b in books)
    total_new = sum(b['new_size'] for b in books)
    total_imgs = sum(b['images'] for b in books)
    total_fixes = sum(b['fixes'] for b in books)
    total_err = sum(b['errors'] for b in books)
    saved = total_orig - total_new
    pct = (saved / float(total_orig) * 100.0) if total_orig else 0.0
    lines = [
        'Done: %d book(s), %d image(s), %d fix(es)%s' % (
            len(books), total_imgs, total_fixes,
            ('   %d error(s)' % total_err) if total_err else ''),
        'Total size: %s → %s  (%+.0f%%)' % (
            _human(total_orig), _human(total_new), -pct),
    ]
    return lines


def ensure_bridge():
    """No-op. Kept for call-site compatibility."""
    return None


def begin(title):
    add_log(f'[CrossPoint] {title}')


def step(tag, message):
    # Only log errors and summary events, skip per-image details.
    if tag in ('INFO', 'DONE', 'IMG-ERR'):
        add_log(f'[CrossPoint] {message}')


def finish(payload):
    for line in _summary_lines(payload):
        add_log(f'[CrossPoint] {line}')
