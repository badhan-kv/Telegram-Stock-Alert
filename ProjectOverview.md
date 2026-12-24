# Project Brief: Telegram-Based Stock Price Alert Bot

## Project Goal
Build an asynchronous Python Telegram bot that allows a user to set, view, and delete stock price alerts. The bot will run a background job to monitor real-time stock prices (specifically European tickers on Xetra/gettex via Yahoo Finance) and send push notifications when target prices are breached.

## Tech Stack
* **Language:** Python 3.10+
* **Market Data:** `yfinance` library
* **Bot Framework:** `python-telegram-bot` (v20+, using `Application` and `job-queue` for async tasks)
* **Storage:** Local JSON file or SQLite database (for persistent storage so alerts survive server restarts)
* **Environment:** `python-dotenv` (for securely loading the Telegram Bot Token)

---

## Core Features & Commands

### 1. Add Alert (`/add`)
* **Usage:** `/add <ticker> <price> <condition>` (e.g., `/add APC.DE 170 above` or `/add BMW.DE 90 below`).
* **Logic:** The bot should validate the inputs, fetch the current price using `yfinance` to confirm the ticker exists, and save the alert to the persistent database.
* **Market Specifics:** The system is designed for Scalable Capital users, so tickers will primarily use the `.DE` suffix to fetch European pricing in Euros.

### 2. List Alerts (`/list`)
* **Logic:** Retrieves all active alerts for the user from the database and returns a cleanly formatted Markdown message listing the ticker, the condition, and the target price.

### 3. Delete Alert (`/delete`)
* **Logic:** Instead of typing out a deletion command, the bot should return an **Inline Keyboard** (clickable buttons).
* **Interaction:** Each active alert gets its own button (e.g., `[ ❌ Delete APC.DE ]`). When tapped, a `CallbackQueryHandler` processes the deletion from the database and updates the chat message to confirm removal.

### 4. Background Price Checker (Job Queue)
* **Logic:** A scheduled async task that runs every 5 minutes.
* **Action:** It iterates through all active alerts in the database, fetches the latest `1d` close price via `yfinance`, and checks if the condition (`above` or `below`) is met.
* **Trigger:** If the condition is met, the bot sends an urgent Markdown-formatted alert message to the user and immediately deletes the triggered alert from the database to prevent spam.

---

## Architecture & Code Standards

* **Async/Await:** The entire script must utilize `async/await` syntax as required by the latest `python-telegram-bot` standards to ensure the bot remains responsive while fetching market data.
* **Error Handling:** Implement `try/except` blocks around the `yfinance` API calls. If Yahoo Finance throttles the request or a ticker fails to load, the bot should gracefully log the error and skip to the next alert without crashing the background loop. But also send notification if this happens three times in a row for the same asset.
* **State Management:** Do not store alerts in a simple memory dictionary (RAM). Implement a lightweight `StorageManager` class to handle reading and writing to a JSON file (or SQLite) so the state is preserved between deployments.
* **Deployment Ready:** Provide the code structured to be easily deployed on a Linux cloud environment (like Render or PythonAnywhere). Generate a `requirements.txt` file and a `.env.example` file alongside the main `bot.py` script.

## Change 2026-12-24
Storage is Supabase, not the local JSON/SQLite file described above. Added: a home PC copy with a two-way synced `alerts.csv`, and a cloud copy that works only while the home copy is down. See `README.md` and `BACKLOG.md`.
