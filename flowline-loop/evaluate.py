#!/usr/bin/env python3
"""
Flowline Loop Evaluator — LLM-as-judge scoring for text artifacts.

Sends the target artifact + rubric to Claude and gets a structured score.
Outputs JSON to stdout with score, breakdown, and feedback.

Usage:
    uv run flowline-loop/evaluate.py --config configs/retention.yaml
"""

import argparse
import json
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

def load_config(config_path: str) -> dict:
    """Load a YAML config file. Uses a minimal parser to avoid extra deps."""
    config = {}
    current_list_key = None

    with open(config_path) as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                current_list_key = None if not stripped.startswith("  -") else current_list_key
                continue

            if stripped.startswith("- ") and current_list_key:
                value = stripped[2:].strip().strip('"').strip("'")
                config[current_list_key].append(value)
                continue

            if ":" in stripped:
                key, _, value = stripped.partition(":")
                key = key.strip()
                value = value.strip()

                if not value:
                    # Could be a list or multiline
                    current_list_key = key
                    config[key] = []
                    continue

                current_list_key = None

                # Handle multiline (|) — read subsequent indented lines
                if value == "|":
                    lines = []
                    for next_line in f:
                        if next_line.startswith("  ") or next_line.startswith("\t"):
                            lines.append(next_line.strip())
                        else:
                            break
                    config[key] = "\n".join(lines)
                    continue

                # Strip quotes
                value = value.strip('"').strip("'")

                # Try numeric
                try:
                    value = int(value)
                except ValueError:
                    try:
                        value = float(value)
                    except ValueError:
                        pass

                config[key] = value

    return config


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

def build_eval_prompt(artifact_text: str, rubric_text: str, constraints: list[str]) -> str:
    """Build the evaluation prompt for the LLM judge."""
    constraints_block = ""
    if constraints:
        constraints_block = "\n## Constraints (hard requirements)\n"
        for c in constraints:
            constraints_block += f"- {c}\n"
        constraints_block += "\nAny constraint violation should significantly reduce the relevant criterion score.\n"

    return f"""You are an expert evaluator scoring a text artifact against a rubric.

## Rubric
{rubric_text}

{constraints_block}

## Artifact to Evaluate
{artifact_text}

## Instructions
1. Score each criterion in the rubric on a scale of 1-10.
2. Compute the overall score as the weighted average (use the weights from the rubric).
3. Provide brief, actionable feedback highlighting the strongest and weakest aspects.

Respond with ONLY valid JSON in this exact format (no markdown, no code fences):
{{
  "score": <float, overall weighted average rounded to 1 decimal>,
  "breakdown": {{
    "<criterion_name>": <int, 1-10>,
    ...
  }},
  "feedback": "<string, 2-3 sentences of actionable feedback>"
}}"""


def evaluate_with_claude(prompt: str) -> dict:
    """Send the evaluation prompt to Claude and parse the response."""
    try:
        import anthropic
    except ImportError:
        print("Error: anthropic package not installed. Run: pip install anthropic", file=sys.stderr)
        sys.exit(1)

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("Error: ANTHROPIC_API_KEY environment variable not set.", file=sys.stderr)
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )

    response_text = message.content[0].text.strip()

    # Try to parse JSON from the response
    try:
        result = json.loads(response_text)
    except json.JSONDecodeError:
        # Try to extract JSON from markdown code fences
        import re
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", response_text, re.DOTALL)
        if match:
            result = json.loads(match.group(1))
        else:
            print(f"Error: Could not parse evaluator response as JSON:\n{response_text}", file=sys.stderr)
            sys.exit(1)

    # Validate structure
    if "score" not in result:
        print("Error: Response missing 'score' field.", file=sys.stderr)
        sys.exit(1)

    result["score"] = round(float(result["score"]), 1)

    return result


def evaluate_with_script(script_path: str, artifact_path: str) -> dict:
    """Run an external evaluation script. Script should output JSON to stdout."""
    import subprocess
    proc = subprocess.run(
        [sys.executable, script_path, artifact_path],
        capture_output=True, text=True
    )
    if proc.returncode != 0:
        print(f"Error: Evaluation script failed:\n{proc.stderr}", file=sys.stderr)
        sys.exit(1)
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Flowline Loop Evaluator")
    parser.add_argument("--config", required=True, help="Path to domain config YAML")
    parser.add_argument("--base-dir", default="flowline-loop",
                        help="Base directory for resolving relative paths (default: flowline-loop)")
    args = parser.parse_args()

    # Resolve base directory
    base_dir = Path(args.base_dir)

    # Load config
    config_path = base_dir / args.config
    if not config_path.exists():
        # Try as absolute or relative to cwd
        config_path = Path(args.config)
    config = load_config(str(config_path))

    # Load target artifact
    target_path = base_dir / config["target_file"]
    if not target_path.exists():
        print(f"Error: Target artifact not found: {target_path}", file=sys.stderr)
        sys.exit(1)
    artifact_text = target_path.read_text()

    # Load rubric
    rubric_path = base_dir / config["rubric"]
    if not rubric_path.exists():
        print(f"Error: Rubric not found: {rubric_path}", file=sys.stderr)
        sys.exit(1)
    rubric_text = rubric_path.read_text()

    # Get constraints
    constraints = config.get("constraints", [])

    eval_mode = config.get("eval_mode", "llm_judge")

    if eval_mode == "llm_judge":
        prompt = build_eval_prompt(artifact_text, rubric_text, constraints)
        result = evaluate_with_claude(prompt)
    elif eval_mode == "script":
        script_path = base_dir / config["eval_script"]
        result = evaluate_with_script(str(script_path), str(target_path))
    elif eval_mode == "composite":
        # Run LLM judge and optionally combine with script scores
        prompt = build_eval_prompt(artifact_text, rubric_text, constraints)
        result = evaluate_with_claude(prompt)
        if "eval_script" in config:
            script_path = base_dir / config["eval_script"]
            script_result = evaluate_with_script(str(script_path), str(target_path))
            # Average the two scores
            weight = config.get("llm_weight", 0.7)
            result["score"] = round(
                result["score"] * weight + script_result["score"] * (1 - weight), 1
            )
            result["script_breakdown"] = script_result.get("breakdown", {})
    else:
        print(f"Error: Unknown eval_mode: {eval_mode}", file=sys.stderr)
        sys.exit(1)

    # Output result as JSON
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
