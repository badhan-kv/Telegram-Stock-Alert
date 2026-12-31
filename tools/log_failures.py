"""
Summarise failed price requests in the bot log (BACKLOG.md story 17).

Usage, from the project folder:  python tools/log_failures.py [bot.log]
Standard library only; read only. Prints totals since the first line and since the last
"Starting bot" line, failures per ticker and per hour, and the tickers that failed three
checks in a row (the case that sends a warning). Hours are in the log's local time.
Counts both the old message ("Failed to check price for X") and, for retries, "Retrying X".
"""
import collections
import re
import sys


def summarise(lines):
    rounds, retries, hours = [], 0, collections.Counter()
    for line in lines:
        if "Checking prices for" in line:
            rounds.append((int(re.search(r"on (\d+) tickers", line).group(1)), set()))
        retries += " - Retrying " in line
        failed = re.search(r"Failed to check price for ([^:]+):", line)
        if failed and rounds:
            rounds[-1][1].add(failed.group(1))
            hours[line[:13]] += 1
    streak, warned, tickers = collections.Counter(), [], collections.Counter()
    for _, failed in rounds:
        for ticker in list(streak):
            if ticker not in failed:
                del streak[ticker]
        for ticker in failed:
            streak[ticker] += 1
            tickers[ticker] += 1
            if streak[ticker] == 3:
                warned.append(ticker)
    print("rounds", len(rounds), "checks", sum(n for n, _ in rounds),
          "failures", sum(tickers.values()), "retries", retries)
    print("three in a row:", warned)
    return tickers, hours


def main():
    with open(sys.argv[1] if len(sys.argv) > 1 else "bot.log", errors="replace") as log:
        lines = log.read().splitlines()
    print("--- whole log")
    tickers, hours = summarise(lines)
    print("per ticker:", tickers.most_common())
    for hour, count in sorted(hours.items()):
        print(" ", hour, count)
    starts = [i for i, line in enumerate(lines) if "Starting bot" in line]
    if starts:
        print("--- since", lines[starts[-1]][:19])
        summarise(lines[starts[-1]:])


main()
