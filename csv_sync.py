"""Two-way sync between a local CSV file and the online alerts table."""
import csv
import io
import json
import logging
import math
import os
import shutil
import time

logger = logging.getLogger(__name__)

COLUMNS = ["id", "ticker", "target_price", "condition"]
CONDITIONS = ("above", "below")
BACKUPS_KEPT = 50


def _values(row):
    return (row["ticker"], float(row["target_price"]), row["condition"])


class CsvAlerts:
    def __init__(self, path, state_path=None, backup_dir=None):
        self.path = path
        folder = os.path.dirname(os.path.abspath(path))
        self.state_path = state_path or os.path.join(folder, "alerts_state.json")
        self.backup_dir = backup_dir or os.path.join(folder, "backups")

    # ---------- file handling ----------

    def read(self):
        """
        Returns (rows, invalid, delimiter, text).
        rows is None if the file does not exist. Raises ValueError if it cannot be trusted.
        """
        try:
            with open(self.path, encoding="utf-8-sig", newline="") as handle:
                text = handle.read()
        except FileNotFoundError:
            return None, [], ",", ""

        lines = text.splitlines()
        if not lines:
            raise ValueError("file is empty (no header line)")
        delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","

        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        header = [name.strip().lower() for name in next(reader)]
        missing = [name for name in COLUMNS if name not in header]
        if missing:
            raise ValueError(f"header is missing column(s): {', '.join(missing)}")

        rows, invalid = [], []
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            record = {name: (cells[i].strip() if i < len(cells) else "") for i, name in enumerate(header)}
            try:
                rows.append(self._parse(record, delimiter))
            except ValueError as error:
                logger.warning(f"Invalid row kept unchanged in {self.path}: {cells} ({error})")
                invalid.append({name: record.get(name, "") for name in COLUMNS})
        return rows, invalid, delimiter, text

    @staticmethod
    def _parse(record, delimiter):
        ticker = record["ticker"].upper()
        condition = record["condition"].lower()
        price_text = record["target_price"]
        if delimiter == ";":
            price_text = price_text.replace(",", ".")
        price = float(price_text)
        if not ticker:
            raise ValueError("ticker is empty")
        if condition not in CONDITIONS:
            raise ValueError("condition must be 'above' or 'below'")
        if not math.isfinite(price):
            raise ValueError("price is not a number")
        alert_id = int(record["id"]) if record["id"] else None
        return {"id": alert_id, "ticker": ticker, "target_price": price, "condition": condition}

    def write(self, rows, invalid, delimiter, previous_text):
        """Replace the file. Returns False if it is locked or was changed since it was read."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(["" if row["id"] is None else row["id"], row["ticker"], row["target_price"], row["condition"]])
        for row in invalid:
            writer.writerow([row[name] for name in COLUMNS])
        text = buffer.getvalue()
        if text == previous_text:
            return True

        temp_path = self.path + ".tmp"
        try:
            try:
                with open(self.path, encoding="utf-8-sig", newline="") as handle:
                    current = handle.read()
            except FileNotFoundError:
                current = ""
            if current != previous_text:
                logger.info("CSV changed during sync; retrying on the next cycle.")
                return False
            if current:
                self._backup()
            with open(temp_path, "w", encoding="utf-8-sig", newline="") as handle:
                handle.write(text)
            os.replace(temp_path, self.path)
        except PermissionError:
            logger.warning(f"{self.path} is open in another program; it will be updated once closed.")
            return False
        return True

    def _backup(self):
        os.makedirs(self.backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copyfile(self.path, os.path.join(self.backup_dir, f"alerts-{stamp}-{time.time_ns() % 10**9}.csv"))
        for name in sorted(os.listdir(self.backup_dir))[:-BACKUPS_KEPT]:
            os.remove(os.path.join(self.backup_dir, name))

    # ---------- sync state ----------

    def _load_state(self):
        try:
            with open(self.state_path, encoding="utf-8") as handle:
                state = json.load(handle)
        except (FileNotFoundError, ValueError):
            return {}, {}
        return (
            {int(key): tuple(value) for key, value in state.get("synced", {}).items()},
            {int(key): tuple(value) for key, value in state.get("pending", {}).items()},
        )

    def _save_state(self, synced, pending):
        temp_path = self.state_path + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump({"synced": synced, "pending": pending}, handle)
        os.replace(temp_path, self.state_path)

    # ---------- merge ----------

    async def sync(self, storage, user_id):
        """Merge the CSV file and the online table. Returns True if the file is up to date."""
        try:
            rows, invalid, delimiter, text = self.read()
        except (ValueError, OSError, csv.Error) as error:
            logger.error(f"CSV not synced, {self.path}: {error}")
            return False

        remote = {a["id"]: a for a in await storage.list_user_alerts(user_id)}
        synced, pending = self._load_state()
        if rows is None:  # no file yet: create it, never treat this as deletions
            rows, synced, pending = [], {}, {}

        # Ids of rows that are unreadable must not be mistaken for deleted rows.
        protected = {int(r["id"]) for r in invalid if r["id"].isdigit()}
        used = {r["id"] for r in rows if r["id"] is not None} | protected

        # Rows without an id: already inserted earlier, identical to an online alert, or new.
        for row in rows:
            if row["id"] is not None:
                continue
            values = _values(row)
            match = next((i for i, v in pending.items() if v == values and i not in used), None)
            if match is not None:
                synced[match] = values
            else:
                match = next((i for i, a in remote.items() if _values(a) == values and i not in used), None)
            if match is None:
                added = await storage.add_alert(user_id, *values)
                match = added[0]["id"]
                remote[match] = added[0]
                synced[match] = values
                pending[match] = values
                # Saved at once so that a locked file cannot cause a second insert.
                self._save_state({**self._load_state()[0]}, pending)
            row["id"] = match
            used.add(match)

        local = {}
        for row in rows:
            local.setdefault(row["id"], row)

        # An emptied file (header only) must not wipe the online list.
        wiped = not rows and not invalid and len(synced) > 1
        if wiped:
            logger.warning("CSV has no rows; online alerts are kept and written back to the file.")
            synced = {}

        result = {}
        for alert_id in set(synced) | set(local) | set(remote):
            base, mine, theirs = synced.get(alert_id), local.get(alert_id), remote.get(alert_id)
            if alert_id in protected:
                continue
            if theirs is None:
                if mine is not None and base is None:
                    logger.warning(f"Row with unknown id {alert_id} kept in the CSV; clear its id to add it.")
                    result[alert_id] = mine
                continue  # deleted or triggered online
            if mine is None:
                if base is not None:
                    await storage.delete_alert(alert_id, user_id=user_id)
                    continue
                values = _values(theirs)  # added online
            elif base is not None and _values(mine) != base and _values(theirs) == base:
                values = _values(mine)  # edited in the CSV
                await storage.update_alert(alert_id, user_id, *values)
            else:
                values = _values(theirs)
            result[alert_id] = {"id": alert_id, "ticker": values[0], "target_price": values[1], "condition": values[2]}

        ordered = sorted(result.values(), key=lambda r: (r["ticker"], r["target_price"], r["id"]))
        if not self.write(ordered, invalid, delimiter, text):
            return False
        new_synced = {r["id"]: _values(r) for r in ordered if r["id"] in remote}
        new_synced.update({i: synced[i] for i in protected if i in synced})
        self._save_state(new_synced, {})
        return True

    # ---------- offline use ----------

    def remove(self, fired):
        """Remove triggered rows while the online table is unreachable."""
        rows, invalid, delimiter, text = self.read()
        if rows is None:
            return False
        return self.write([r for r in rows if (r["id"], *_values(r)) not in fired], invalid, delimiter, text)
