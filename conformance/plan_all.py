import argparse
import json
import pathlib

from .catalog import profiles
from .runner import main as run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path)
    args = parser.parse_args()
    root = args.output or pathlib.Path(__file__).resolve().parent / "results/plans"
    root.mkdir(parents=True, exist_ok=True)
    summary = {}
    for profile in profiles:
        path = root / (profile + ".json")
        assert run(["--profile", profile, "--plan", "--report", str(path)]) == 0
        result = json.loads(path.read_text())
        assert result["counts"]["PASS"] == 0
        assert result["counts"]["FAIL"] == 0
        summary[profile] = result["counts"]
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("All profiles explicitly pending/not-applicable; no production passes")


if __name__ == "__main__":
    main()
