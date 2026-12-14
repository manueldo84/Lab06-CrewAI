"""
Lab 7 - Behavior Trees with Python for Autonomous Agents
Scenario : Campus Delivery Robot (py_trees 2.x)

Run one scenario:
    python lab7_behavior_tree.py normal        -> a) normal delivery
    python lab7_behavior_tree.py low_battery   -> b) low battery at the start
    python lab7_behavior_tree.py obstacle      -> c) obstacle on the path
    python lab7_behavior_tree.py all           -> runs all three, one after the other
Add --fast to skip the 0.5 s pause between ticks, e.g.  python lab7_behavior_tree.py all --fast

Tree design (see README.md for the diagram):

    [?] Root (Selector)                      <- priority: recharge first, then deliver, else idle
     |-- [->] Recharge (Sequence)
     |     |-- [-^-] BatteryLow (Inverter)   <- decorator 1
     |     |     `-- BatteryOK
     |     `-- [T] ChargeTimeout (Timeout)   <- decorator 2
     |           `-- GoToDock
     |-- [->] Delivery (Sequence, memory)
     |     |-- ParcelAvailable
     |     |-- PickParcel
     |     |-- [R] TryRoutes (Retry x3)      <- decorator 3
     |     |     `-- [?] Navigate (Selector)
     |     |           |-- [->] FollowRoute (Sequence)
     |     |           |     |-- PathClear
     |     |           |     `-- MoveToDestination
     |     |           `-- TakeOtherRoute
     |     |-- DeliverParcel
     |     `-- ReturnToDock
     `-- Idle
"""

import sys
import time
from datetime import datetime

import py_trees
from py_trees.common import Status, Access

# ---------------------------------------------------------------------------
# Constants for the simulation
# ---------------------------------------------------------------------------
LOW_BATTERY = 20        # below this the robot must recharge (from the lab brief)
FULL_BATTERY = 100
CHARGE_PER_TICK = 25    # % added per tick while docked
MOVE_COST = 5           # % used per tick while moving with the parcel
ROUTE_LENGTH = {"A": 5, "B": 7}   # ticks needed on each route; B is the longer detour
TRAVEL_TICKS = 2        # ticks to drive between office and dock (either way)


# ---------------------------------------------------------------------------
# Base class: every behaviour gets its own blackboard client (TASK 2)
# ---------------------------------------------------------------------------
class RobotBehaviour(py_trees.behaviour.Behaviour):
    """Common parent. Registers the shared blackboard keys this behaviour needs."""

    KEYS = {}   # filled in by each subclass: {"key": Access.READ or Access.WRITE}

    def __init__(self, name):
        super().__init__(name)
        self.bb = self.attach_blackboard_client(name=name)
        for key, access in self.KEYS.items():
            self.bb.register_key(key=key, access=access)

    def log(self, msg):
        print(f"      [{self.name}] {msg}")


# ===========================================================================
# TASK 1 - CONDITIONS (never change the world, only check it)
# ===========================================================================
class BatteryOK(RobotBehaviour):
    """SUCCESS if the battery is good enough to work.
    While the robot is charging it must reach 100% before it counts as OK.
    Without this, the robot would stop charging at 20% and leave the dock
    straight away (two thresholds = hysteresis)."""
    KEYS = {"battery": Access.READ, "charging": Access.READ}

    def update(self):
        needed = FULL_BATTERY if self.bb.charging else LOW_BATTERY
        if self.bb.battery >= needed:
            return Status.SUCCESS
        return Status.FAILURE


class ParcelAvailable(RobotBehaviour):
    """SUCCESS while there is a parcel to deliver (waiting at the office or already carried)."""
    KEYS = {"parcel_status": Access.READ}

    def update(self):
        if self.bb.parcel_status in ("waiting", "carried"):
            return Status.SUCCESS
        return Status.FAILURE


class PathClear(RobotBehaviour):
    """SUCCESS if there is no obstacle on the current route."""
    KEYS = {"obstacle": Access.READ, "route": Access.READ}

    def update(self):
        if self.bb.obstacle:
            self.log(f"obstacle on route {self.bb.route}!")
            return Status.FAILURE
        return Status.SUCCESS


# ===========================================================================
# TASK 1 - ACTIONS (change the world through the blackboard)
# ===========================================================================
class GoToDock(RobotBehaviour):
    """Drive to the dock (RUNNING), then charge (RUNNING) until full, then SUCCESS."""
    KEYS = {"battery": Access.WRITE, "position": Access.WRITE, "charging": Access.WRITE}

    def initialise(self):
        self.travel_left = 0 if self.bb.position == "dock" else TRAVEL_TICKS

    def update(self):
        if self.travel_left > 0:                       # still driving to the dock
            self.travel_left -= 1
            self.bb.position = "dock" if self.travel_left == 0 else "driving to dock"
            self.log(f"heading to dock ({self.travel_left} tick(s) left)")
            return Status.RUNNING
        self.bb.charging = True                        # docked: charge up
        self.bb.battery = min(FULL_BATTERY, self.bb.battery + CHARGE_PER_TICK)
        self.log(f"charging... battery {self.bb.battery}%")
        if self.bb.battery >= FULL_BATTERY:
            self.bb.charging = False
            return Status.SUCCESS
        return Status.RUNNING


class PickParcel(RobotBehaviour):
    """Go to the office if needed (RUNNING), then pick up the parcel (SUCCESS)."""
    KEYS = {"parcel_status": Access.WRITE, "position": Access.WRITE}

    def initialise(self):
        self.travel_left = 0 if self.bb.position == "office" else TRAVEL_TICKS

    def update(self):
        if self.bb.parcel_status == "carried":        # already holding it (e.g. after recharging)
            return Status.SUCCESS
        if self.travel_left > 0:
            self.travel_left -= 1
            self.bb.position = "office" if self.travel_left == 0 else "driving to office"
            self.log(f"going to the office ({self.travel_left} tick(s) left)")
            return Status.RUNNING
        self.bb.parcel_status = "carried"
        self.log("parcel picked up")
        return Status.SUCCESS


class MoveToDestination(RobotBehaviour):
    """Move one step per tick (RUNNING) and use battery each tick. SUCCESS on arrival.
    Progress is kept on the blackboard, so if the robot is interrupted to recharge
    it continues from where it stopped instead of starting again."""
    KEYS = {"battery": Access.WRITE, "position": Access.WRITE,
            "route": Access.READ, "progress": Access.WRITE}

    def update(self):
        length = ROUTE_LENGTH[self.bb.route]
        self.bb.progress += 1
        self.bb.battery -= MOVE_COST
        self.bb.position = f"route {self.bb.route} step {self.bb.progress}/{length}"
        self.log(f"moving: {self.bb.position}, battery {self.bb.battery}%")
        if self.bb.progress >= length:
            self.bb.position = "staff room"
            return Status.SUCCESS
        return Status.RUNNING


class TakeOtherRoute(RobotBehaviour):
    """Fallback when the path is blocked: switch to route B and report FAILURE,
    so the Retry decorator above tries the route again on the next tick."""
    KEYS = {"route": Access.WRITE, "obstacle": Access.WRITE, "progress": Access.WRITE}

    def update(self):
        if self.bb.route == "A":
            self.bb.route = "B"
            self.bb.obstacle = False          # route B is clear in this simulation
            self.bb.progress = 0              # start the new route from the beginning
            self.log("switching to route B")
        return Status.FAILURE                 # this attempt failed -> let Retry try again


class DeliverParcel(RobotBehaviour):
    """Hand over the parcel at the staff room."""
    KEYS = {"parcel_status": Access.WRITE, "position": Access.READ}

    def update(self):
        if self.bb.position != "staff room":
            return Status.FAILURE
        self.bb.parcel_status = "delivered"
        self.log("parcel delivered!")
        return Status.SUCCESS


class ReturnToDock(RobotBehaviour):
    """Drive back to the dock (RUNNING for a few ticks), then SUCCESS."""
    KEYS = {"position": Access.WRITE, "battery": Access.WRITE}

    def initialise(self):
        self.ticks_left = 3

    def update(self):
        self.ticks_left -= 1
        self.bb.battery -= 2
        if self.ticks_left > 0:
            self.bb.position = "returning to dock"
            self.log(f"returning to dock ({self.ticks_left} tick(s) left)")
            return Status.RUNNING
        self.bb.position = "dock"
        self.log("back at the dock")
        return Status.SUCCESS


class Idle(RobotBehaviour):
    """Lowest priority: nothing to do, so wait at the dock."""
    def update(self):
        return Status.SUCCESS


# ===========================================================================
# BUILD THE TREE (TASKS 1 and 3)
# ===========================================================================
def create_tree():
    # --- Recharge branch -------------------------------------------------
    # DECORATOR 1: Inverter. We only have a BatteryOK condition, but this branch must
    # run when the battery is NOT ok. Inverter turns SUCCESS<->FAILURE, so we reuse
    # the same condition instead of writing a second "BatteryLow" class.
    battery_low = py_trees.decorators.Inverter(name="BatteryLow", child=BatteryOK("BatteryOK"))

    # DECORATOR 2: Timeout. If docking and charging take longer than 10 s (e.g. the dock
    # is broken), give up with FAILURE instead of waiting forever.
    charge = py_trees.decorators.Timeout(name="ChargeTimeout", child=GoToDock("GoToDock"), duration=10.0)

    # memory=False: the battery is re-checked on every tick
    recharge = py_trees.composites.Sequence(name="Recharge", memory=False,
                                            children=[battery_low, charge])

    # --- Delivery branch -------------------------------------------------
    follow_route = py_trees.composites.Sequence(name="FollowRoute", memory=False,
                                                children=[PathClear("PathClear"),
                                                          MoveToDestination("MoveToDestination")])
    navigate = py_trees.composites.Selector(name="Navigate", memory=False,
                                            children=[follow_route, TakeOtherRoute("TakeOtherRoute")])

    # DECORATOR 3: Retry. If the path is blocked, Navigate fails after switching route;
    # Retry runs it again (up to 3 failures) so the robot tries the other route
    # instead of giving up on the delivery.
    try_routes = py_trees.decorators.Retry(name="TryRoutes", child=navigate, num_failures=3)

    # memory=True: steps already finished (e.g. PickParcel) are not repeated while a later
    # step is RUNNING
    delivery = py_trees.composites.Sequence(name="Delivery", memory=True, children=[
        ParcelAvailable("ParcelAvailable"),
        PickParcel("PickParcel"),
        try_routes,
        DeliverParcel("DeliverParcel"),
        ReturnToDock("ReturnToDock"),
    ])

    # --- Root ------------------------------------------------------------
    # Selector (fallback): tries children left to right and stops at the first one that
    # does not fail. Recharge is first, so a low battery always has priority, even in
    # the middle of a delivery.
    root = py_trees.composites.Selector(name="Root", memory=False,
                                        children=[recharge, delivery, Idle("Idle")])
    return root


# ===========================================================================
# SCENARIOS (TASK 5) - each one only changes the starting blackboard values
# ===========================================================================
SCENARIOS = {
    "normal":      {"battery": 80, "obstacle": False, "info": "a) normal delivery"},
    "low_battery": {"battery": 15, "obstacle": False, "info": "b) low battery at the start (15%)"},
    "obstacle":    {"battery": 80, "obstacle": True,  "info": "c) obstacle on route A"},
}


def set_up_blackboard(scenario):
    """Write the starting world state to the shared blackboard (TASK 2)."""
    py_trees.blackboard.Blackboard.clear()                 # fresh blackboard for each run
    writer = py_trees.blackboard.Client(name="Scenario")
    for key in ("battery", "parcel_status", "obstacle", "position", "route", "charging", "progress"):
        writer.register_key(key=key, access=Access.WRITE)
    writer.battery = scenario["battery"]
    writer.parcel_status = "waiting"
    writer.obstacle = scenario["obstacle"]
    writer.position = "office"
    writer.route = "A"
    writer.charging = False
    writer.progress = 0
    return writer


def show_blackboard(bb):
    print(f"    blackboard: battery={bb.battery}%  parcel={bb.parcel_status}  "
          f"obstacle={bb.obstacle}  position={bb.position}  route={bb.route}")


# ===========================================================================
# TICK LOOP (TASK 4)
# ===========================================================================
def run(name, max_ticks=20, pause=0.5):
    scenario = SCENARIOS[name]
    print("\n" + "=" * 72)
    print(f"SCENARIO {scenario['info']}  |  user: "
          f"{__import__('os').getenv('USERNAME') or __import__('os').getenv('USER')}  |  "
          f"{datetime.now():%Y-%m-%d %H:%M:%S}")
    print("=" * 72)

    bb = set_up_blackboard(scenario)
    tree = py_trees.trees.BehaviourTree(root=create_tree())
    tree.setup(timeout=5)

    for tick in range(1, max_ticks + 1):
        print(f"\n--- Tick {tick} ---")
        tree.tick()
        print(py_trees.display.unicode_tree(root=tree.root, show_status=True))
        show_blackboard(bb)
        if bb.parcel_status == "delivered" and bb.position == "dock":
            print(f"\n*** Mission complete in {tick} ticks. Final battery {bb.battery}% ***")
            break
        time.sleep(pause)
    else:
        print(f"\n*** Stopped after {max_ticks} ticks. parcel={bb.parcel_status}, "
              f"position={bb.position} ***")


def save_tree_diagram():
    """TASK 4: save the tree as a PNG (needs Graphviz + pydot) and always as text."""
    root = create_tree()
    with open("tree_ascii.txt", "w", encoding="utf-8") as f:
        f.write(py_trees.display.ascii_tree(root))
    try:
        py_trees.display.render_dot_tree(root, name="delivery_robot_tree")
        print("Saved delivery_robot_tree.png / .svg / .dot and tree_ascii.txt")
    except Exception as err:   # Graphviz not installed -> keep the ASCII version
        print(f"Saved tree_ascii.txt (PNG skipped: {err.__class__.__name__}, install Graphviz + pydot)")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    pause = 0.0 if "--fast" in sys.argv else 0.5
    choice = args[0] if args else "normal"

    save_tree_diagram()
    if choice == "all":
        for scenario_name in SCENARIOS:
            run(scenario_name, pause=pause)
    elif choice in SCENARIOS:
        run(choice, pause=pause)
    else:
        print("Usage: python lab7_behavior_tree.py [normal | low_battery | obstacle | all] [--fast]")
