"""
Find where price requests time out (BACKLOG.md stories 17 and 18). One-off diagnosis, no tests.

Usage, from any folder:  python tools/yahoo_timeouts.py trace [--rounds 6]
                         python tools/yahoo_timeouts.py curl [--count 30]
trace: compares a new session per request with one shared session over 12 tickers, printing
       each failed address, its duration and the error. 6 rounds take about 5 minutes.
curl:  times plain HTTPS requests to Yahoo and to Google over IPv4 and IPv6 with the system's
       curl, listing those that fail or take over 2 s. 30 per case take about 2 minutes.
One request at a time with a pause between; Yahoo publishes no limit, so keep counts modest.
Needs the project's Python environment. Certificate checks are off, as in bot.py.
"""
import argparse
import collections
import logging
import os
import subprocess
import time
import urllib.parse

from curl_cffi import requests as curl_requests
import yfinance as yf

TICKERS = ["ETN", "ASML", "NXPI", "ENR.DE", "SIE.DE", "IFX.DE", "RWE.DE", "AMBA", "OIH",
           "RRX", "RHM.DE", "SPCX"]


def new_session():
    return curl_requests.Session(verify=False, impersonate="chrome")


def trace(rounds):
    logging.disable(logging.CRITICAL)
    yf.config.debug.hide_exceptions = False
    original, calls, mode = curl_requests.Session.request, collections.Counter(), ""

    def traced(self, method, url, *a, **k):
        parts = urllib.parse.urlsplit(url)
        address = parts.netloc + "/" + parts.path.split("/")[1]
        start = time.time()
        calls[mode, address] += 1
        try:
            return original(self, method, url, *a, **k)
        except Exception as e:
            print(mode, "FAIL", address, round(time.time() - start, 1), str(e)[:90], flush=True)
            raise

    curl_requests.Session.request = traced
    shared = new_session()
    for mode in ("new-session-each", "one-shared-session"):
        failed = count = 0
        start = time.time()
        for _ in range(rounds):
            for symbol in TICKERS:
                session = shared if mode == "one-shared-session" else new_session()
                count += 1
                try:
                    failed += yf.Ticker(symbol, session=session).history(period="1d").empty
                except Exception:
                    failed += 1
                time.sleep(1)
        print("==", mode, "failed", failed, "of", count, "seconds", round(time.time() - start))
    for key, value in sorted(calls.items()):
        print(key, value)


def plain(count):
    curl = "curl.exe" if os.name == "nt" else "curl"
    fields = "%{http_code};%{remote_ip};%{time_namelookup};%{time_connect};%{time_appconnect};%{time_total};%{exitcode}"
    for family in ("-4", "-6"):
        for host in ("query2.finance.yahoo.com", "www.google.com"):
            bad = []
            for i in range(count):
                out = subprocess.run(
                    [curl, family, "-s", "-o", os.devnull, "--connect-timeout", "10", "-m", "15",
                     "-w", fields, f"https://{host}/robots.txt"],
                    capture_output=True, text=True).stdout
                values = out.split(";")
                if i == 0:
                    print("sample", family, host, out)
                if values[-1] != "0" or float(values[5]) > 2:
                    bad.append(out)
                time.sleep(0.7)
            print("==", family, host, "bad or slow", len(bad), "of", count)
            for line in bad:
                print("  ", line)


parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["trace", "curl"])
parser.add_argument("--rounds", type=int, default=6)
parser.add_argument("--count", type=int, default=30)
args = parser.parse_args()
trace(args.rounds) if args.mode == "trace" else plain(args.count)
