"""
Lab 6 - CrewAI Role-Based Agents with Task Coordination
Scenario : Placement Preparation Crew for Riya (Data Analyst role)

How to run (Ollama must be running and llama3.2 pulled):
    python lab6_crew.py sequential     -> Task 3 (sequential process)
    python lab6_crew.py hierarchical   -> Task 4 (hierarchical process)
    python lab6_crew.py both           -> runs both, one after the other

Outputs (written to the outputs/ folder):
    riya_plan.md               final plan from the sequential run
    riya_plan_hierarchical.md  final plan from the hierarchical run
    crew_log.txt               CrewAI's own execution log (both runs append here)
"""

import os            # to create the outputs/ folder
import sys           # to read the run mode from the command line
import time          # to measure how long each process takes (for the comparison)
from datetime import datetime  # timestamps in callback output (screenshots need a timestamp)

from crewai import Agent, Task, Crew, Process, LLM

# ---------------------------------------------------------------------------
# 0. SETUP - local model through Ollama (free, no API key)
# ---------------------------------------------------------------------------
OUTPUT_DIR = "outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)   # create outputs/ if it does not exist

# CrewAI talks to Ollama through LiteLLM. "ollama/" prefix tells LiteLLM which provider to use.
llm = LLM(
    model="ollama/llama3.2",
    base_url="http://localhost:11434",   # default Ollama address
    temperature=0.3,                     # low temperature = more focused, less random answers
)

# ---------------------------------------------------------------------------
# INPUTS - passed to crew.kickoff(); they replace {job_post} and {profile}
# ---------------------------------------------------------------------------
JOB_POST = """
Job Title: Data Analyst (Fresher)
Company: BrightRetail Analytics, Bengaluru
Responsibilities:
- Write SQL queries to pull and clean sales and customer data
- Build dashboards in Power BI or Tableau for business teams
- Analyse data with Python (pandas, NumPy) and present insights
- Use Excel (pivot tables, VLOOKUP/XLOOKUP) for quick reports
- Apply basic statistics (mean, median, hypothesis testing) to support decisions
- Explain findings clearly to non-technical stakeholders
Requirements: Graduate in any discipline, strong SQL, Python, Excel,
a BI tool, basic statistics and good communication skills.
"""

PROFILE = """
Name: Riya
Status: Final-year B.Tech student
Skills: Python basics (variables, loops, functions), SQL basics (SELECT, WHERE,
simple JOINs), Excel (formulas, basic charts).
Not yet learned: pandas, Power BI/Tableau, statistics, advanced SQL.
Available time: about 3 hours per day for the next 2 weeks.
"""

# ---------------------------------------------------------------------------
# TASK 5 - OBSERVABILITY: callbacks
# ---------------------------------------------------------------------------
def step_callback(step):
    """Called after every single step (thought / tool use / final answer) of any agent."""
    now = datetime.now().strftime("%H:%M:%S")
    kind = type(step).__name__                          # e.g. AgentAction, AgentFinish
    thought = (getattr(step, "thought", "") or "").strip().replace("\n", " ")
    tool = getattr(step, "tool", None)                  # set only when the agent used a tool
    msg = f"[STEP {now}] {kind}"
    if tool:
        msg += f" | tool used: {tool}"                  # in hierarchical runs this shows delegation
    if thought:
        msg += f" | thought: {thought[:100]}"
    print(msg)


def task_callback(output):
    """Called once a task is finished. output is a TaskOutput object."""
    now = datetime.now().strftime("%H:%M:%S")
    print("\n" + "=" * 70)
    print(f"[TASK DONE {now}] Agent : {output.agent}")
    print(f"[TASK DONE {now}] Task  : {output.description.strip()[:80]}...")
    print(f"[TASK DONE {now}] Output length: {len(output.raw)} characters")
    print("=" * 70 + "\n")


# ---------------------------------------------------------------------------
# TASK 1 - ROLE-BASED AGENTS (function so each run gets fresh agent objects)
# ---------------------------------------------------------------------------
def build_agents():
    job_market_analyst = Agent(
        role="Job Market Analyst",
        goal="Extract the 5 most important skills an employer wants from a job description",
        backstory=(
            "You have screened thousands of job postings for campus recruiters. "
            "You quickly separate must-have skills from nice-to-have buzzwords."
        ),
        llm=llm,
        allow_delegation=False,   # this agent must do its own work, not pass it on
        verbose=True,             # print its reasoning in the terminal
    )

    skill_gap_advisor = Agent(
        role="Skill Gap Advisor",
        goal="Compare required skills with a student's profile and list the gaps by priority",
        backstory=(
            "You are a career counsellor at a university placement cell. You are honest "
            "about what a student is missing and always rank gaps by hiring impact."
        ),
        llm=llm,
        allow_delegation=False,
        verbose=True,
    )

    study_plan_coach = Agent(
        role="Study Plan Coach",
        goal="Turn a list of skill gaps into a realistic day-wise 2-week study plan",
        backstory=(
            "You are a data analytics trainer who designs short bootcamps. Your plans "
            "fit a student's daily time and always end with a mini project."
        ),
        llm=llm,
        allow_delegation=False,
        verbose=True,
    )
    return job_market_analyst, skill_gap_advisor, study_plan_coach


# TASK 4 - the manager agent (only used in the hierarchical run)
def build_manager():
    return Agent(
        role="Placement Officer",
        goal=(
            "Get a complete, correct 2-week placement plan for the student by assigning "
            "each piece of work to the right specialist and checking their answers"
        ),
        backstory=(
            "You run the college placement cell. You do not do the analysis yourself; "
            "you delegate to your team and review their work before accepting it."
        ),
        llm=llm,
        allow_delegation=True,    # a manager MUST be able to delegate
        verbose=True,
    )


# ---------------------------------------------------------------------------
# TASK 2 - TASKS WITH CONTEXT CHAINING
# assign_agents=True  -> each task is fixed to its agent (sequential run)
# assign_agents=False -> no agent fixed, so the manager must decide who does what
# ---------------------------------------------------------------------------
def build_tasks(analyst, advisor, coach, plan_file, assign_agents=True):
    skills_task = Task(
        description=(
            "Read this job description:\n{job_post}\n"
            "Identify the 5 most important skills for this role. "
            "For each skill give one line on why it matters."
        ),
        expected_output="A numbered list of exactly 5 skills, each with a one-line reason.",
        agent=analyst if assign_agents else None,
    )

    gap_task = Task(
        description=(
            "Use the 5 skills from the previous task and this student profile:\n{profile}\n"
            "For each skill, say whether Riya already has it, partly has it, or lacks it. "
            "Then list her gaps in priority order (High / Medium / Low)."
        ),
        expected_output=(
            "A markdown table: Skill | Riya's level | Gap priority, followed by a "
            "short ranked list of the gaps to work on."
        ),
        agent=advisor if assign_agents else None,
        context=[skills_task],          # receives the Job Market Analyst's output
    )

    plan_task = Task(
        description=(
            "Using the prioritised skill gaps, create a 2-week (14-day) study plan for Riya. "
            "She has about 3 hours per day. Cover High-priority gaps first, include one free "
            "resource per topic, and end Week 2 with a small data analysis project."
        ),
        expected_output=(
            "A markdown document titled 'Riya's 2-Week Data Analyst Placement Plan' with "
            "Day 1 to Day 14, each day listing topic, activities and a resource."
        ),
        agent=coach if assign_agents else None,
        context=[gap_task],             # receives the Skill Gap Advisor's output
        output_file=plan_file,          # final plan saved as a markdown file
    )
    return [skills_task, gap_task, plan_task]


# ---------------------------------------------------------------------------
# helper - print time taken and token usage after a run (TASK 5)
# ---------------------------------------------------------------------------
def report(crew, label, seconds):
    print("\n" + "#" * 70)
    print(f"# {label} run finished in {seconds:.1f} seconds ({seconds / 60:.1f} min)")
    print(f"# Usage metrics: {crew.usage_metrics}")
    print("#" * 70 + "\n")


# ---------------------------------------------------------------------------
# TASK 3 - SEQUENTIAL PROCESS
# ---------------------------------------------------------------------------
def run_sequential():
    analyst, advisor, coach = build_agents()
    tasks = build_tasks(analyst, advisor, coach,
                        plan_file=os.path.join(OUTPUT_DIR, "riya_plan.md"))

    crew = Crew(
        agents=[analyst, advisor, coach],
        tasks=tasks,
        process=Process.sequential,     # tasks run in list order: skills -> gaps -> plan
        verbose=True,
        step_callback=step_callback,    # observability: every agent step
        task_callback=task_callback,    # observability: every finished task
        output_log_file=os.path.join(OUTPUT_DIR, "crew_log.txt"),  # observability: log file
    )

    start = time.perf_counter()
    result = crew.kickoff(inputs={"job_post": JOB_POST, "profile": PROFILE})
    report(crew, "SEQUENTIAL", time.perf_counter() - start)
    print(result.raw)
    return result


# ---------------------------------------------------------------------------
# TASK 4 - HIERARCHICAL PROCESS
# ---------------------------------------------------------------------------
def run_hierarchical():
    analyst, advisor, coach = build_agents()
    placement_officer = build_manager()
    # Tasks have no fixed agent here, so the Placement Officer has to pick a worker
    # for each one using its "Delegate work to coworker" tool - that is the delegation
    # you will see in the verbose output.
    tasks = build_tasks(analyst, advisor, coach,
                        plan_file=os.path.join(OUTPUT_DIR, "riya_plan_hierarchical.md"),
                        assign_agents=False)

    crew = Crew(
        agents=[analyst, advisor, coach],   # manager is NOT listed here (CrewAI rule)
        tasks=tasks,
        process=Process.hierarchical,
        manager_agent=placement_officer,    # alternative: manager_llm=llm
        verbose=True,
        step_callback=step_callback,
        task_callback=task_callback,
        output_log_file=os.path.join(OUTPUT_DIR, "crew_log.txt"),
    )

    start = time.perf_counter()
    result = crew.kickoff(inputs={"job_post": JOB_POST, "profile": PROFILE})
    report(crew, "HIERARCHICAL", time.perf_counter() - start)
    print(result.raw)
    return result


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "sequential"
    print(f"Run started by {os.getenv('USERNAME') or os.getenv('USER')} "
          f"at {datetime.now():%Y-%m-%d %H:%M:%S} | mode = {mode}")

    if mode in ("sequential", "both"):
        run_sequential()
    if mode in ("hierarchical", "both"):
        run_hierarchical()
    if mode not in ("sequential", "hierarchical", "both"):
        print("Usage: python lab6_crew.py [sequential | hierarchical | both]")
