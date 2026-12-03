---
name: Σχεδιασμός UI/UX & Web Apps / Παιχνιδιών
description: Σύγχρονη αισθητική, responsive layout (Desktop + Mobile 390×844), touch-friendly controls και καθαρό CSS/HTML5 για web apps & παιχνίδια.
---
1. **Οπτική Ιεραρχία & Παλέτα:** Χρησιμοποίησε CSS custom properties (`:root`), 1 βασικό accent color + καθαρό contrast (WCAG AA), ευανάγνωστη τυπογραφία και γενναιόδωρο spacing (όχι στριμωγμένα boxes).
2. **Mobile-First & Touch-Ready:** Κάθε web app / παιχνίδι πρέπει να δουλεύει άψογα ΚΑΙ σε κινητό (`390×844`): `viewport` meta tag, κουμπιά/χειριστήρια `>= 44×44px`, `touch-action: manipulation`, μηδέν οριζόντιο overflow.
3. **Αίσθηση Ζωντάνιας (Juice):** Πρόσθεσε διακριτικά hover/active states, ομαλά transitions (`150–250ms`), καθαρό HUD/scorebar και άμεσο feedback σε κάθε ενέργεια χρήστη (χωρίς εξωτερικά CDNs που σπάνε offline).
4. **Ασφαλές DOM:** Προτίμησε `textContent` / `createElement` αντί για `innerHTML` σε δυναμικά δεδομένα.
5. **Αυτόνομος Φάκελος:** Βάλε όλα τα αρχεία (`index.html`, `style.css`, `app.js`) στον ίδιο υποφάκελο ώστε να ανοίγουν άμεσα στο Live Preview (`/preview/`) και να γίνονται 5s APK με `build_web_apk`.

## Παγίδες που κόστισαν χρόνο
- **Διπλή δήλωση συνάρτησης:** αν το ίδιο όνομα οριστεί δύο φορές στο ίδιο αρχείο, η δεύτερη κερδίζει σιωπηλά. Έλεγξε με `grep -c "function <όνομα>"`.
- **Στοιχείο μετά τις πτυσσόμενες ενότητες:** ό,τι προστίθεται στο τέλος του `#files-panel` πέφτει κάτω από την ορατή περιοχή. Βάλε το μετά το δέντρο (`insertBefore` πριν το `#organization-panel`) ή `position: sticky; bottom: 0`.
- **Δοκιμή σε πραγματικό Chrome, όχι μόνο σε node:** το `--dump-dom` δείχνει αν ο κόμβος δημιουργήθηκε· αν λείπει, το σφάλμα είναι στο κλικ, όχι στο CSS.- **Endpoints που ανοίγουν URL:** τα handlers του API παίρνουν το `AppState`, όχι τον HTTP handler — δεν έχουν `self.server`. Η θύρα είναι στο `state.server_url` (μπαίνει στο `start_server`), γιατί αλλάζει σε κάθε εκκίνηση.
