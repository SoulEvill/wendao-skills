# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Make or validate a single status line. No network access or implicit trust."""
import argparse
import re

STATES = ("received", "testing", "blocked", "verified", "adopted", "declined", "rolled-back")
PIN = r"[0-9a-f]{40}"
NUMBER = r"[1-9][0-9]{0,5}"
STATE = "(?:" + "|".join(STATES) + ")"
LINE = re.compile(rf"WD1 ({PIN}) ({NUMBER}) ({STATE})")


def prepare(commit, sequence, state):
    text = f"WD1 {commit} {sequence} {state}"
    if not LINE.fullmatch(text):
        raise ValueError("Expected a full lowercase Git commit, sequence 1 to 999999 and supported state")
    return text


def update(item, line):
    """Build a guarded local edit for a dedicated release item after origin review."""
    match = LINE.fullmatch(line.removesuffix("\n"))
    if not match or item["state"] != "Waiting" or item["held"]:
        raise ValueError("Expected one status line and an unheld Waiting release item")
    pin, seq, state = match.groups()
    tags = item["tags"]
    if [t for t in tags if t.startswith("release-")] != ["release-" + pin]:
        raise ValueError("Wrong or ambiguous release")
    prior = [t for t in tags if t.startswith("receipt-")]
    if prior:
        previous = re.fullmatch(rf"receipt-({NUMBER})-({STATE})", prior[0])
        if not previous or len(prior) != 1:
            raise ValueError("Ambiguous local status")
        if previous.groups() == (seq, state):
            return None
        if int(seq) <= int(previous[1]):
            raise ValueError("Late or conflicting status. Reconcile with the approved sender")
    patch = dict(tags=[t for t in tags if t not in prior] + [f"receipt-{seq}-{state}"],
                 next=f"Reported {state} (update {seq}, {pin[:12]}). Check the approved thread before follow-up or closure.")
    return dict(op="edit", id=item["id"], revision=item["revision"], patch=patch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    parser.add_argument("sequence", type=int)
    parser.add_argument("state", choices=STATES)
    args = parser.parse_args()
    try:
        print(prepare(args.commit, args.sequence, args.state))
    except ValueError as error:
        parser.error(str(error))
