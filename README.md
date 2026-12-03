# Elder Emergency Assistant: Backend

Python 3 only. No installs.

## Run
    python server.py
- Elder app:  http://localhost:8000
- Caregiver:  http://localhost:8000/caregiver

## Demo with two devices
1. Run the server on your laptop. Open the elder app on the laptop (localhost allows mic and GPS).
2. On the same Wi-Fi, open `http://<laptop-ip>:8000/caregiver` on your phone (find the IP with ipconfig).
3. Add a contact on the caregiver page (priority 1).
4. On the elder app, tap Ambulance, wait for the countdown. The alert appears on the phone within 3 seconds.
5. Tap "On my way" on the phone. The elder screen then shows who is coming.
6. Leave an alert unanswered for 60 seconds to show escalation to priority-2 contacts.

For the elder app on a phone with mic and GPS, it needs HTTPS: use a tunnel such as `ngrok http 8000`.

## Real SMS (optional)
    set TWILIO_SID=...  set TWILIO_TOKEN=...  set TWILIO_FROM=+1...   (Windows)
Without these, SMS are simulated and shown in the dashboard outbox.

## Settings
ESCALATE_AFTER=60 (seconds), CHECKIN_HOURS=24 (raises an alert if the "I'm OK today" check-in is missed; 0 = off)

## API
| Method | Path | Purpose |
|---|---|---|
| POST | /api/alerts | Create alert, notify priority-1 contacts |
| GET | /api/alerts, /api/alerts/<id> | List or read alerts |
| POST | /api/alerts/<id>/ack | Caregiver acknowledges |
| GET/POST | /api/contacts | Contacts with priority |
| POST | /api/checkin | Daily "I'm OK" check-in |
| GET | /api/stats | Totals, acknowledged, escalated, avg response time |
| GET | /api/outbox | Messages sent or simulated |

Database: SQLite file `emergency.db` (tables: alerts, contacts, checkins, outbox).
