#!/usr/bin/env python3
"""Selftest deterministic healthcheck planner."""

from __future__ import annotations

from healthcheck_plan import FORBIDDEN_FRAGMENTS, HEALTHCHECK_MODES, SUPPORTED_PLATFORMS, assert_plan_safe, plan_healthcheck


def main() -> int:
    problems: list[str] = []
    for platform_name in SUPPORTED_PLATFORMS:
        for mode in HEALTHCHECK_MODES:
            plan = plan_healthcheck(mode, platform_name, format_json=True)
            if plan["mode"] != mode or plan["platform"] != platform_name:
                problems.append(f"bad plan identity for {platform_name}/{mode}")
            if len(plan["commands"]) != 1:
                problems.append(f"expected one top-level command for {platform_name}/{mode}")
            command = plan["commands"][0]
            argv = command["argv"]
            if platform_name == "windows" and argv[:2] != ["py", "-3"]:
                problems.append("windows plan must use py -3")
            if platform_name in {"macos", "linux"} and argv[0] != "python3":
                problems.append(f"{platform_name} plan must use python3")
            if ["--mode", mode] != argv[2:4] and ["--mode", mode] != argv[3:5]:
                problems.append(f"{platform_name}/{mode} missing --mode")
            if "--format" not in argv or "json" not in argv:
                problems.append(f"{platform_name}/{mode} missing JSON format")
            if "--summary-only" not in argv:
                problems.append(f"{platform_name}/{mode} missing bounded summary output flag")
            try:
                assert_plan_safe(plan)
            except ValueError as exc:
                problems.append(str(exc))
            rendered = " ".join(argv).lower()
            for fragment in FORBIDDEN_FRAGMENTS:
                if fragment in rendered:
                    problems.append(f"forbidden fragment found: {fragment}")
    if problems:
        print("FAIL healthcheck plan selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS healthcheck plan selftest")
    print(f"checked_modes: {', '.join(HEALTHCHECK_MODES)}")
    print(f"checked_platforms: {', '.join(SUPPORTED_PLATFORMS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
