#!/usr/bin/env python3
"""Run the Liquibook Boost.Test unit-test binary and compare its failures
against the documented known-failures list.

Exit status:
  0  failures match scripts/ci/known_failures.txt exactly (known failures are
     still printed, so they stay visible)
  1  a test failed that is not on the list, a listed test failed a different
     number of assertions, a listed test no longer fails, the binary crashed,
     or a sanitizer reported an error
"""
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
KNOWN = os.path.join(HERE, "known_failures.txt")


def load_known(path):
    known = {}
    with open(path) as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            name, count = line.rsplit(None, 1)
            known[name] = int(count)
    return known


def main():
    if len(sys.argv) < 2:
        print("usage: check_unit_tests.py <unit-test-binary> [known_failures.txt]")
        return 2
    binary = sys.argv[1]
    known = load_known(sys.argv[2] if len(sys.argv) > 2 else KNOWN)

    junit = os.path.abspath("liquibook_unit_test.junit.xml")
    if os.path.exists(junit):
        os.remove(junit)
    proc = subprocess.run(
        [binary, "--logger=HRF,error,stdout:JUNIT,all," + junit, "--report_level=no"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    output = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout)
    print(output)

    problems = []
    sanitizer = re.findall(r"ERROR: (?:Address|Leak|Thread|Memory)Sanitizer: [^\n]+|runtime error: [^\n]+", output)
    for s in sanitizer:
        problems.append("sanitizer report: " + s)

    # Boost.Test exit codes: 0 = success, 201 = test failures (boost::exit_test_failure),
    # 200 = test setup error. A negative rc means killed by a signal (crash).

    if not os.path.exists(junit):
        problems.append("no JUnit log produced by the test binary")
        actual = {}
        total = None
    else:
        root = ET.parse(junit).getroot()
        total = int(root.attrib.get("tests", 0))
        failed_cases = int(root.attrib.get("failures", 0)) + int(root.attrib.get("errors", 0))
        actual = {}
        for tc in root.iter("testcase"):
            n = sum(1 for c in tc if c.tag in ("failure", "error"))
            if n:
                actual[tc.attrib.get("name")] = n

    if proc.returncode < 0 or proc.returncode == 200:
        problems.append("test binary exited abnormally: rc=%d" % proc.returncode)
    elif proc.returncode not in (0, 201):
        problems.append("unexpected test binary exit code %d" % proc.returncode)
    elif failed_cases is not None and (proc.returncode == 0) != (failed_cases == 0):
        problems.append("test binary exit code %d disagrees with %d failed test cases in the JUnit log"
                        % (proc.returncode, failed_cases))

    print("=" * 72)
    print("Liquibook unit-test check: %s test cases run" % total)
    print("Known failures (documented in scripts/ci/known_failures.txt):")
    for name in sorted(known):
        got = actual.get(name, 0)
        status = "still failing (expected)" if got == known[name] else (
            "NO LONGER FAILING - please remove it from the list" if got == 0 else
            "failed assertion count changed: expected %d, got %d" % (known[name], got))
        print("  - %-45s %d expected  -> %s" % (name, known[name], status))
        if got != known[name]:
            problems.append("known-failure mismatch for %s: %s" % (name, status))

    unexpected = {k: v for k, v in actual.items() if k not in known}
    if unexpected:
        print("NEW failures (not in the known-failures list):")
        for name in sorted(unexpected):
            print("  - %s (%d failed assertions)" % (name, unexpected[name]))
            problems.append("new failing test: %s" % name)
    else:
        print("No new failures.")

    if problems:
        print("RESULT: FAIL")
        for p in problems:
            print("  * " + p)
        return 1
    print("RESULT: OK (only the documented known failures)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
