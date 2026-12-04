---
name: data-files
description: Επεξεργασία CSV/JSON/XML/YAML, συμπίεση/αποσυμπίεση ZIP, επεξεργασία εικόνων και ακριβείς μαθηματικοί/οικονομικοί υπολογισμοί.
category: documents
triggers: csv, json, zip, εικόνα, image, resize, μετατροπή, υπολογισμός, convert
tools: convert_data_file, zip_manager, image_tools, calculate_expression
---
1. Για μετατροπές ανάμεσα σε CSV/JSON/Excel/YAML, κάλεσε `convert_data_file` (μέσω `tool_search`).
2. Για δημιουργία ή εξαγωγή αρχείων ZIP, κάλεσε `zip_manager` (και `run_command` μόνο αν απαιτείται εξωτερικό format π.χ. 7z).
3. Για αλλαγή μεγέθους, περικοπή ή μετατροπή εικόνων, κάλεσε `image_tools`.
4. Για οικονομικούς/μαθηματικούς υπολογισμούς ακριβείας, κάλεσε `calculate_expression`.
