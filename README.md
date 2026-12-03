# Sahaya Emergency Assistant

**An Emergency Assistance and Monitoring System for Elderly People**

## Project Overview

Sahaya Emergency Assistant is a prototype designed to support elderly people during emergencies and help caregivers monitor their well-being. It provides emergency alerts, voice-based assistance, medicine reminders, fall detection, and caregiver monitoring through a simple interface.

The system aims to improve communication between elderly users and caregivers and support faster responses during emergency situations.

## Key Features

- **Emergency Assistance:** Allows elderly users to trigger emergency alerts using touch or voice input.
- **Multilingual Support:** Supports English, Hindi, Telugu, Kannada, and Tamil.
- **Fall Detection:** Includes a fall-detection feature to identify potential fall incidents.
- **Inactivity Monitoring:** Monitors inactivity and supports caregiver follow-up.
- **Medicine Reminders:** Provides medication reminders and tracks adherence.
- **Risk Scoring:** Uses risk-based assessment to support emergency escalation.
- **Caregiver Console:** Provides caregivers with an interface to monitor alerts and user well-being.
- **Wellbeing Check-ins:** Supports regular check-ins to monitor elderly users.
- **Medical ID:** Stores essential medical information for emergency reference.
- **Offline Alert Queue:** Supports queuing alerts when connectivity is unavailable.
- **Audit Trail:** Maintains a record of relevant system activities.

## Technologies Used

- Python
- HTML
- CSS
- JavaScript
- SQLite
- Git and GitHub

## Project Structure

```text
Sahaya-Emergency-Assistant/
│
├── server.py
├── README.md
├── .gitignore
├── emergency.db
│
└── static/
    ├── index.html
    └── caregiver.html
```

*Note: The database file is excluded from Git through `.gitignore`.*

## How to Run the Project

1. Clone the repository:

```bash
git clone https://github.com/vaishnavikrishna09/Sahaya-Emergency-Assistant.git
```

2. Navigate to the project folder:

```bash
cd Sahaya-Emergency-Assistant
```

3. Install the required dependencies according to the project configuration.

4. Start the application:

```bash
python server.py
```

5. Open the application in your browser:

```text
http://localhost:8000
```

6. Open the caregiver console:

```text
http://localhost:8000/caregiver
```

## Project Objective

The main objective of Sahaya Emergency Assistant is to provide a simple technology-based support system for elderly people by combining emergency assistance, health-related reminders, monitoring, and caregiver communication.

## Disclaimer

This project is a prototype developed for demonstration purposes. It is not a replacement for professional medical services or a certified emergency response system.
