"""Ο browser του agent ανοίγει μόνο δημόσιες σελίδες· για τις σελίδες του έργου δείχνει τον σωστό δρόμο.

Στη δοκιμή «Tenda Courier» (2026-12-01) ο agent έχασε ~40 βήματα: file://, localhost, ψάξιμο για jsdom
και εγκατεστημένο Chrome, επαναλαμβανόμενα screenshots. Η απόρριψη μένει ίδια (SSRF)· αλλάζει μόνο το μήνυμα.
"""
from __future__ import annotations

LOCAL_PAGE_HINT = (
    " Ο browser ανοίγει μόνο δημόσιες σελίδες του internet· τοπικά αρχεία (file://), localhost και ιδιωτικές "
    "διευθύνσεις δεν θα ανοίξουν ποτέ. Για σελίδα του έργου χρησιμοποίησε smoke_check(path) — ελέγχει HTML, "
    "scripts και assets — και node -e για τη λογική. Μην ψάχνεις άλλον browser (Chrome, jsdom, puppeteer) "
    "και μην βγάζεις screenshots εκτός αν το ζήτησε ο χρήστης· ο χρήστης θα ανοίξει τη σελίδα ο ίδιος."
)


def check_public_url(url, validate) -> None:
    """Τρέχει τον έλεγχο SSRF· σε απόρριψη προσθέτει οδηγία για τοπικές σελίδες."""
    try:
        validate(url)
    except PermissionError as exc:
        raise PermissionError(str(exc) + LOCAL_PAGE_HINT) from exc
