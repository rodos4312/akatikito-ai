---
name: Dogfood QA — Δοκιμή Εφαρμογής σαν Πραγματικός Χρήστης
description: Επαλήθευση web apps, παιχνιδιών και CLI εργαλείων με πραγματική εκτέλεση, έλεγχο runtime errors, mobile viewport και screenshot πριν την παράδοση.
---
1. **Έλεγχος Σύνταξης Πρώτα:** Τρέξε `node --check` σε κάθε `.js` αρχείο ή `python -m py_compile` σε κάθε `.py` αρχείο πριν δοκιμάσεις το UI.
2. **Πραγματική Εκτέλεση (όχι υποθέσεις):** Άνοιξε/τρέξε το app τοπικά (ή με `browser_fetch` + screenshot / smoke script) και έλεγξε ότι φορτώνει χωρίς uncaught JS exceptions, 404 assets ή σπασμένο layout.
3. **Δοκιμή Βασικών Ροών:** Πάτα/έλεγξε την κύρια ροή (Start → Play/Action → Reset/Save) και επιβεβαίωσε ότι τα controls δουλεύουν σε Desktop ΚΑΙ σε Mobile (`390×844`).
4. **Ειλικρινής Αναφορά:** Ξεχώρισε ξεκάθαρα τι επαληθεύτηκε πραγματικά (π.χ. `node --check`, tests, local preview, APK `apksigner verify`) από ό,τι δεν δοκιμάστηκε ακόμα (π.χ. φυσικό κινητό).
