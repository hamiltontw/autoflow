# Flowline Loop

An autonomous optimization framework for text artifacts. Adapted from [autoresearch](https://github.com/karpathy/autoresearch) by Andrej Karpathy.

Instead of optimizing neural network code on a GPU, this framework optimizes **any text artifact** (emails, marketing copy, curricula, schedules) using **LLM-as-judge scoring** against domain-specific rubrics.

## How It Works

The core loop is identical to autoresearch:

```
read artifact → modify it → evaluate against rubric → keep improvement / discard regression → repeat
```

Each iteration takes seconds (no GPU needed). Claude runs the loop autonomously, tracked via git.

## Setup

To set up a new optimization run, work with the user to:

1. **Choose a domain config**: Select from `configs/` (e.g., `retention.yaml`, `lead_nurture.yaml`) or create a custom one.
2. **Agree on a run tag**: Propose a tag based on today's date and domain (e.g., `retention-mar11`). The branch `flowline/<tag>` must not already exist.
3. **Create the branch**: `git checkout -b flowline/<tag>` from current main.
4. **Read the config**: Load the domain config to understand the target file, rubric, constraints, and evaluation mode.
5. **Read the rubric**: Understand the scoring criteria in the referenced rubric file.
6. **Read or create the target artifact**: If a target artifact already exists in `target/`, read it. If not, create an initial version based on the config's `seed_instructions`.
7. **Verify evaluate.py works**: Run `uv run flowline-loop/evaluate.py --config configs/<domain>.yaml` to confirm the evaluator is functional and get a baseline score.
8. **Initialize results.tsv**: Create `results.tsv` with just the header row. The baseline will be recorded after the first evaluation.
9. **Confirm and go**: Confirm setup looks good.

Once you get confirmation, kick off the optimization loop.

## Optimization

**What you CAN do:**
- Modify the target artifact file (the file specified in the config's `target_file` field). This is the ONLY file you edit during the loop.
- Rewrite, restructure, add, remove, or completely reimagine the content.
- Try different tones, formats, lengths, orderings, CTAs, subject lines, etc.

**What you CANNOT do:**
- Modify `evaluate.py`. It is read-only during optimization.
- Modify the rubric. It is read-only during optimization (the human defines what "good" means).
- Change the config. The constraints are fixed for the run.

**The goal is simple: get the highest score (1-10) from the evaluator.** Everything about the artifact is fair game as long as it stays within the constraints defined in the config.

**Constraints** defined in the config (e.g., word limits, tone requirements, required mentions) are hard requirements. The evaluator will penalize violations, but you should also self-check compliance before committing.

**Simplicity criterion**: All else being equal, clearer and more concise is better. A small score improvement that makes the artifact confusing or bloated is not worth it. Removing unnecessary content while maintaining or improving the score is a win.

**The first run**: Your very first evaluation should always establish the baseline — evaluate the artifact as-is before making any changes.

## Evaluation

Run the evaluator:

```bash
uv run flowline-loop/evaluate.py --config configs/<domain>.yaml > eval.log 2>&1
```

The evaluator outputs a JSON result:

```json
{
  "score": 7.5,
  "breakdown": {
    "empathy": 8,
    "value_reminder": 7,
    "clear_cta": 7,
    "urgency_balance": 8,
    "tone": 7
  },
  "feedback": "Strong empathy in message 1, but the CTA in message 3 could be more specific..."
}
```

Extract the overall score:

```bash
python3 -c "import json; print(json.load(open('eval.log'))['score'])"
```

## Logging Results

When an iteration is done, log it to `results.tsv` (tab-separated).

The TSV has a header row and 5 columns:

```
commit	score	status	iteration	description
```

1. git commit hash (short, 7 chars)
2. score achieved (e.g., 7.5) — use 0.0 for errors
3. status: `keep`, `discard`, or `error`
4. iteration number (1, 2, 3, ...)
5. short text description of what this iteration tried

Example:

```
commit	score	status	iteration	description
a1b2c3d	6.2	keep	1	baseline
b2c3d4e	6.8	keep	2	added personalization tokens and parent name
c3d4e5f	6.5	discard	3	switched to urgent tone (too pushy per rubric)
d4e5f6g	7.1	keep	4	shortened messages and added specific class mentions
```

## The Optimization Loop

LOOP FOREVER:

1. Look at the current state: read the target artifact and the most recent results.
2. Decide on a modification strategy. Consider:
   - What the rubric rewards most heavily
   - What the evaluator feedback said about weaknesses
   - What previous iterations tried (avoid repeating failed approaches)
   - The constraints in the config
3. Modify the target artifact with your experimental idea.
4. git commit the change.
5. Run the evaluator: `uv run flowline-loop/evaluate.py --config configs/<domain>.yaml > eval.log 2>&1`
6. Read the results: `cat eval.log`
7. If the evaluator errored, check the log and fix. If you can't fix after a few attempts, skip this idea.
8. Record the results in results.tsv (do NOT commit results.tsv — leave it untracked).
9. If the score improved (higher), keep the commit — you've advanced the artifact.
10. If the score is equal or worse, `git reset --hard HEAD~1` to discard the change.

**Errors**: If the evaluator errors (API issues, malformed output), retry once. If it persists, log "error" and move on.

**NEVER STOP**: Once the loop has begun, do NOT pause to ask the human. They may be away and expect you to continue indefinitely. If you run out of ideas:
- Re-read the rubric for angles you haven't tried
- Re-read the evaluator feedback from recent iterations
- Try combining elements from previous near-misses
- Try radically different approaches (different structure, different voice, different length)
- Try A/B variations within the artifact

The loop runs until the human interrupts you.

## Domain Configs

Configs live in `configs/` and define the parameters for an optimization run:

```yaml
domain: retention              # Human-readable domain name
target_file: target/retention_sequence.md  # The artifact to optimize
rubric: rubrics/retention.md   # Scoring criteria
eval_mode: llm_judge           # Evaluation method (llm_judge | script | composite)
max_iterations: 50             # Soft cap (log a note but keep going if productive)
constraints:                   # Hard requirements for the artifact
  - "Keep each message under 200 words"
  - "Maintain warm, encouraging tone"
  - "Include a clear call-to-action in every message"
seed_instructions: |           # Used to create initial artifact if none exists
  Create a 4-message re-engagement sequence for a swim school
  targeting families whose children haven't attended in 30+ days.
```

## Rubrics

Rubrics live in `rubrics/` and define scoring criteria. Each criterion is scored 1-10, and the overall score is the weighted average. See existing rubrics for the format.
