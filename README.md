# TB Eltville – Turnierportal (MVP)

## Installation
Docker Engine mit Compose installieren (Windows: Docker Desktop). `.env.example` als `.env` kopieren. Alle Passwörter und geheimen Schlüssel durch unterschiedliche starke Zufallswerte ersetzen. ORS_API_KEY von HeiGIT eintragen. Lokal SITE=http://localhost und COOKIE_SECURE=false belassen. Auf VPS Domain per DNS auf Server zeigen lassen, SITE auf Domain (ohne http://) und COOKIE_SECURE=true setzen. Ports 80/443 freigeben, Datenbank nicht öffentlich freigeben. `docker compose up -d --build` ausführen. Browser öffnen, mit ADMIN_FIRST, ADMIN_LAST, ADMIN_PASSWORD anmelden. Vereinscode nur intern verteilen. Admin-Konto und Code werden beim ersten Start angelegt; spätere Änderungen in der Oberfläche vornehmen.

## Betrieb
Die Datei Turniere.csv im Projektstamm wird bei jedem Start anhand ihrer SHA-256-Prüfsumme mit dem letzten erfolgreichen Import verglichen. Eine geänderte Datei auf main wird nach dem Deployment automatisch verarbeitet. Dieselbe Datei löst keinen erneuten Import aus. Die Administration zeigt Fortschritt, Ergebnis und Warnungen. CSV im Format der Beispieldatei mit Semikolon und UTF-8 oder Windows-1252 speichern.

Bei der Turnierart Meisterschaft wird nur der Veranstalter HES berücksichtigt. Die Regel gilt auch für manuelle Einträge.

Die Kombination aus Name, Ort und Startdatum identifiziert ein Turnier. Bestehende Meldungen bleiben erhalten. Fehlende Turniere werden nicht automatisch gelöscht. Ein nachgetragener Ort wird bei eindeutigem Namen und Startdatum dem bisherigen Eintrag mit offenem Ort zugeordnet. Bei weiteren Änderungen dieser Identitätsfelder die Zuordnung prüfen.

Ausschreibungen der bekannten Verbandsseiten werden bei geänderter CSV lokal geprüft. Für PDF-Vermerke ohne Link durchsucht das Portal den DBV-Kalender. Startzeiten.csv enthält die geprüften Zuordnungen für die Prüfsummen in reviewed_pdfs.json. Neue Dokumente benötigen eindeutige Textzeilen mit Altersklasse, Disziplin und Uhrzeit, bei mehrtägigen Turnieren zusätzlich den Spieltag. Scans und unklare Angaben werden nicht geschätzt. Es werden keine PDF-Texte an KI-Anbieter übertragen.

Straßenfahrzeit ohne Live-Verkehr, auf volle Minuten aufgerundet; unbekannte Zeiten nur für Admin sichtbar. PDF-Analyse lokal auf dem Server. Keine Schätzung fehlender Angaben. Admin kann Turniere manuell anlegen und Konkurrenzen als JSON bearbeiten. Beispiel: [{"age":"U15","discipline":"Einzel","gender":"Jungen","day":"Samstag","start":"09:00","field_size":32,"field_unit":"Spieler"}].

## Einschränkungen / vor produktivem Einsatz
Keine Live-API- oder Docker-End-to-End-Tests durchgeführt. PDF ohne Textschicht muss manuell ausgewertet werden. Keine Pagination, automatische Absageerkennung oder automatische Entfernung vergangener Turniere implementiert. Import kann manuell korrigierte importierte Daten überschreiben. Frontend nutzt natives JavaScript statt Vue; Caddy statt Nginx für einfaches HTTPS. Kein automatischer Backup-Job; regelmäßig `docker compose exec -T db pg_dump -U postgres portal > backup.sql` ausführen und verschlüsselt extern sichern. Kein offizieller DBV-Meldeexport oder externe Anmeldung. Teilnehmernamen nur für angemeldete Konten sichtbar. Datenschutzinformation, Löschkonzept, Prüfung der Nutzungsbedingungen des DBV und Auftragsverarbeitung vor Einsatz klären. Keine personenbezogenen Daten an die PDF-Analyse senden; Ausschreibungen können Veranstalterkontaktdaten enthalten. Passwortreset durch Admin, keine E-Mail. Bestehende Sessions werden bei Passwortwechsel nicht widerrufen. Kein produktionsreifes Sicherheitsaudit. Rate-Limit im Prozess, nicht dauerhaft. Bei identischen Namen ist nur ein Konto möglich.

Logs: `docker compose logs -f app`. Stoppen: `docker compose down` (ohne -v, damit Daten erhalten bleiben).

## Automatisch auf Render veröffentlichen

1. Im [Render-Dashboard](https://dashboard.render.com/) mit GitHub anmelden. Unter **New → Blueprint** das Repository **VanWarbux/TbeTournamentPortal** verbinden. Bei Bedarf GitHub nur für dieses Repository freigeben.
2. Als Branch **main** und als Pfad **render.yaml** wählen. Die Vorschau muss einen Docker-Webdienst und PostgreSQL 16 mit 1 GB Speicher in Frankfurt zeigen. [Preise](https://render.com/pricing) und Gesamtbetrag prüfen, bevor du den kostenpflichtigen Plan bestätigst.
3. Nur bei Render die fünf Eingaben hinterlegen. ADMIN_FIRST und ADMIN_LAST sind Vor- und Nachname für die Anmeldung. ADMIN_PASSWORD ist ein neues, einzigartiges Passwort. REGISTRATION_CODE ist ein separater geheimer Vereinscode. ORS_API_KEY ist der Schlüssel für die Fahrzeiten. Ohne Fahrzeiten sehen normale Benutzer keine Turniere. Die Datenbankverbindung und das Sitzungsgeheimnis kommen automatisch von Render.
4. Erst nach Freigabe den Blueprint anwenden. Bei **Live** die HTTPS-Adresse des Webdienstes öffnen, anmelden und unter Administration den Import prüfen. Der erste Import kann mehrere Minuten dauern. Die lokale Datenbank mit Benutzern und Meldungen bleibt auf dem PC. Für eine Übernahme vor Freigabe an den Verein eine separate Migration planen.
5. Updates auf **main** lösen automatisch einen neuen Build und ein Deployment aus. Der Pfad /healthz prüft die Datenbankverbindung. Bei Problemen unter Events und Logs nachsehen. Keine Geheimnisse in Git, Screenshots oder Chat kopieren.

Änderungen an Turniere.csv auf main veröffentlichen. Bei Änderungen des Admin-Passworts oder Vereinscodes nach dem ersten Start die Administration verwenden. Vor dem Vereinsbetrieb Datenschutz, Auftragsverarbeitung, Sicherungen und Wiederherstellung klären.

## Fristerinnerung auf dem Debian-Server

Der systemd-Timer tbe-reminder.timer startet täglich um 00:00 Uhr (Europe/Berlin) eine Sammelmail. Berücksichtigt werden ausschließlich offene Wünsche mit Meldeschluss am folgenden Kalendertag. Eine erfolgreiche Übergabe an Gmail wird pro Frist in settings vermerkt. Ohne Treffer erfolgt kein Versand. Empfänger und SMTP-Zugang sind außerhalb des Repositories auf dem Server konfiguriert.

Ein Test mit `./compose exec -T app python deadline_mail.py --preview-date 2026-12-18` im Serververzeichnis /opt/turnierportal gibt nur die Anzahl für den Folgetag aus. Der Test sendet keine E-Mail. Status prüfen mit `journalctl -u tbe-reminder.service`.
