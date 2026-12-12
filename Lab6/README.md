# Lab 6 – CrewAI Role-Based Agents with Task Coordination

**Scenario:** Placement Preparation Crew. It reads a Data Analyst job description and builds a 2-week placement plan for Riya, a final-year student who knows Python basics, SQL basics and Excel.

**Stack:** Python 3.13 · CrewAI (crewai[litellm]) · Ollama llama3.2, running locally with no API key

## Folder structure

```
Lab6/
├── lab6_crew.py
├── README.md
├── outputs/
│   ├── riya_plan.md                 # sequential run
│   ├── riya_plan_hierarchical.md    # hierarchical run
│   └── crew_log.txt                 # CrewAI log from both runs
└── screenshots/
```

## How to run

```bash
ollama pull llama3.2
pip install "crewai[litellm]"
python lab6_crew.py sequential      # Task 3
python lab6_crew.py hierarchical    # Task 4
```

## Agent and task design

| Agent | Role | Goal | Task | Context received |
|---|---|---|---|---|
| Job Market Analyst | Reads job postings | Extract the 5 most important skills | skills_task: list 5 skills, each with a reason, from {job_post} | None (gets {job_post} input) |
| Skill Gap Advisor | Career counsellor | Compare skills with the profile and rank the gaps | gap_task: build a Skill / Level / Priority table from {profile} | Output of skills_task |
| Study Plan Coach | Analytics trainer | Turn the gaps into a day-wise 2-week plan | plan_task: write a Day 1–14 plan and save it to riya_plan.md | Output of gap_task |
| Placement Officer (manager, hierarchical only) | Placement cell head | Delegate each task to the right specialist and review the work | No task of its own; it manages all three | Everything, via its delegation tools |

All worker agents use allow_delegation=False and verbose=True. The manager uses allow_delegation=True.

## Observability used (Task 5)

1. output_log_file="outputs/crew_log.txt" on the Crew
2. step_callback prints every agent step and the tool used. In the hierarchical run this shows Delegate work to coworker / Ask question to coworker.
3. task_callback prints which agent finished which task
4. crew.usage_metrics and wall-clock time are printed after each kickoff

## Results (run on 12 Dec 2026, Intel i5 7th gen, CPU only)

| | Sequential | Hierarchical |
|---|---|---|
| Time taken | 318.8 s (5.3 min) | 751.8 s (12.5 min) |
| Total tokens (prompt / completion) | 7,116 (3,708 / 3,408) | 37,136 (25,212 / 11,924) |
| Successful requests | 9 | 36 |
| Plan quality | 14 days, high-priority gaps first, ends with a project; some paid resources, no Excel | 10 weekdays at 1 h/day, adds ML and R, gap analysis lost |

## Comparison

The sequential process gave the better plan. It kept to 14 days, followed the gap priorities (statistics and the BI tool first) and ended with a data analysis project, although it still listed some paid resources and left out Excel. The hierarchical run took 751.8 seconds compared with 318.8 seconds, and used about five times as many tokens (37,136 against 7,116), because the manager needed extra LLM calls to plan, delegate and finish each task. Delegation was clearly visible in the hierarchical run: the Placement Officer called delegate_work_to_coworker three times. However, it named the coworker only in the third call, so the first two tasks went to the wrong agents and the Job Market Analyst was never used. The manager also replaced the skill-gap result with a 73-character sentence and shortened the plan instructions, which is why the final plan covered only ten weekdays at one hour a day. With a small local model, the sequential process with explicit context passing was faster, cheaper and more reliable.

## Learnings

- context is what makes coordination work in a sequential crew: each agent sees the full output of the task it depends on.
- Hierarchical mode only helps if the manager model can use tools reliably. llama3.2 (3B) sometimes left out the coworker name, returned tool-call JSON as its answer, and accepted work without reviewing it.
- Instructions can be distorted at the hand-off from manager to worker. The 14-day and 3-hours-per-day requirements were lost.
- Observability made these problems visible. task_callback showed the 73-character output, the log kept every output, and usage_metrics measured the cost of the manager layer. step_callback printed nothing in CrewAI 1.15.52.

## Screenshots

screenshots/seq_* are from the sequential run (start, agent answers, metrics, plan file, log). screenshots/hier_* are from the hierarchical run (the three delegations, the 73-character answer, metrics, plan file).
