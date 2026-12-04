---
name: youtube
description: Κατεβάζει τραγούδια (MP3) ή βίντεο από YouTube (με αυτόματη εγκατάσταση yt-dlp/ffmpeg αν λείπουν) ή εξάγει απομαγνητοφώνηση/περίληψη.
category: general
triggers: youtube, τραγούδι, mp3, κατέβασε, video, transcript, βίντεο, playlist
tools: run_command, youtube_transcript
---
1. Αν ο χρήστης ζητά **σύνοψη ή κείμενο** από YouTube βίντεο, κάλεσε απευθείας `youtube_transcript` (μέσω `tool_search`).
2. Αν ο χρήστης ζητά **λήψη τραγουδιού (MP3/M4A) ή βίντεο (MP4)**:
   - Έλεγξε αν υπάρχουν `yt-dlp` και `ffmpeg` με `run_command` (`where yt-dlp` και `where ffmpeg`).
   - Αν λείπει το `yt-dlp`, εγκατέστησέ το αυτόματα με `run_command`: `python -m pip install -U yt-dlp`.
   - Αν λείπει το `ffmpeg` (χρειάζεται για μετατροπή σε MP3), εγκατέστησέ το με `winget install -e --id Gyan.FFmpeg` (ή χρησιμοποίησε `-f bestaudio` αν δεν υπάρχει winget).
3. Κατέβασε στον φάκελο που ζήτησε ο χρήστης (π.χ. Μουσική/Desktop/Downloads) με:
   - Για ήχο MP3: `yt-dlp -x --audio-format mp3 --audio-quality 0 -P "<φάκελος>" "<url>"`
   - Για βίντεο MP4: `yt-dlp -f "bv*+ba/b" --merge-output-format mp4 -P "<φάκελος>" "<url>"`
4. Επαλήθευσε το τελικό αρχείο στον δίσκο και ανάφερε το ακριβές όνομα και τη διαδρομή.
