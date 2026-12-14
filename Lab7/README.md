# Lab 7: Behavior Trees with Python for Autonomous Agents

**Scenario:** a campus delivery robot. It picks up a parcel at the office, takes it to a staff room and returns to the dock. It recharges first when the battery is below 20%, and switches route when its path is blocked.

**Stack:** Python 3.10+ · py_trees 2.x · optional Graphviz + pydot for the tree image

## How to run

```bash
pip install py_trees pydot
python lab7_behavior_tree.py normal        # a) normal delivery
python lab7_behavior_tree.py low_battery   # b) low battery at the start
python lab7_behavior_tree.py obstacle      # c) obstacle on the path
python lab7_behavior_tree.py all           # all three
```
Each run ticks the tree up to 20 times, 0.5 s apart, and prints the tree with its status after every tick. Add --fast to skip the pause. Every run also saves tree_ascii.txt and, if Graphviz is installed, delivery_robot_tree.png.

On Windows, run the script in the VS Code terminal or Windows Terminal. The old cmd font shows the ✓ and ✕ symbols as boxes. To save the PNG on Windows, also run with UTF-8 mode (python -X utf8 lab7_behavior_tree.py normal), because the tree label contains the Ⓜ "memory" symbol.

**Status markers in the printed tree:** [✓] SUCCESS · [✕] FAILURE · [*] RUNNING · [-] not ticked this time (INVALID)

## Tree design

![Behavior tree](delivery_robot_tree.png)

```
[o] Root                     Selector: recharge > deliver > idle
    [-] Recharge             Sequence
        -^- BatteryLow       Inverter(BatteryOK)
        -^- ChargeTimeout    Timeout(GoToDock, 10 s)
    {-} Delivery             Sequence with memory
        --> ParcelAvailable
        --> PickParcel
        -^- TryRoutes        Retry(Navigate, 3 failures)
            [o] Navigate     Selector
                [-] FollowRoute   Sequence: PathClear -> MoveToDestination
                --> TakeOtherRoute
        --> DeliverParcel
        --> ReturnToDock
    --> Idle
```
Legend: [o] Selector, [-] Sequence, {-} Sequence with memory, -^- decorator, --> behaviour.

| Node | Type | What it does |
|---|---|---|
| BatteryOK | Condition | SUCCESS if battery ≥ 20%. While charging it needs 100%, so the robot doesn't leave the dock at 21% |
| ParcelAvailable | Condition | SUCCESS if the parcel is waiting or being carried |
| PathClear | Condition | SUCCESS if there is no obstacle on the current route |
| GoToDock | Action | Drives to the dock (RUNNING), then charges +25% per tick (RUNNING) until 100% |
| PickParcel | Action | Goes to the office if needed (RUNNING), then picks up the parcel |
| MoveToDestination | Action | RUNNING for one tick per route step (route A = 5, route B = 7), using 5% battery each tick |
| TakeOtherRoute | Action | Switches to route B and returns FAILURE, so that Retry tries again |
| DeliverParcel | Action | Hands over the parcel at the staff room |
| ReturnToDock | Action | RUNNING for 3 ticks, then SUCCESS at the dock |
| Idle | Action | Lowest priority. Nothing left to do |

## Blackboard

All state is stored on the py_trees blackboard. There are no global variables. Each behaviour registers only the keys it needs, with READ or WRITE access.

| Key | Written by | Read by |
|---|---|---|
| battery | GoToDock, MoveToDestination, ReturnToDock | BatteryOK |
| charging | GoToDock | BatteryOK |
| parcel_status (waiting / carried / delivered) | PickParcel, DeliverParcel | ParcelAvailable |
| obstacle | scenario set-up, TakeOtherRoute | PathClear |
| position | all movement actions | DeliverParcel, GoToDock, PickParcel |
| route, progress | TakeOtherRoute, MoveToDestination | PathClear, MoveToDestination |

## Decorators

| Decorator | Where | Why |
|---|---|---|
| **Inverter** | around BatteryOK | The recharge branch must run when the battery is *not* OK. Inverting the existing condition avoids writing a second BatteryLow class |
| **Retry** (3 failures) | around Navigate | When the path is blocked, Navigate switches route and fails. Retry runs it again, so the robot tries the other route instead of giving up on the delivery |
| **Timeout** (10 s) | around GoToDock | If docking or charging takes too long, for example because the dock is broken, the branch fails instead of waiting forever |

## Scenario results

| Scenario | Starting state | How the tree reacted | Ticks | Final battery |
|---|---|---|---|---|
| a) Normal | battery 80%, no obstacle | Recharge failed, so Delivery ran: pick up → 5 moves on route A → deliver → return | 7 | 49% |
| b) Low battery | battery 15% | Inverter turned BatteryOK's FAILURE into SUCCESS, so Recharge ran first: 2 ticks to the dock, 4 ticks charging to 100%, then the normal delivery | 15 | 69% |
| c) Obstacle | obstacle on route A | PathClear failed, TakeOtherRoute switched to route B, and Retry recorded "1 failure from 3". On the next tick the robot followed route B (7 steps) | 10 | 39% |

### Screenshots (screenshots/)

| File | Shows |
|---|---|
| a_normal_start.png / a_normal_end.png | Tick 1 with MoveToDestination [*] running; tick 7 with Mission complete in 7 ticks |
| b_low_battery_start.png / b_low_battery_end.png | Tick 1 with BatteryLow [✓] -- failure -> success and GoToDock [*]; tick 15 with Mission complete in 15 ticks |
| c_obstacle_start.png / c_obstacle_end.png | Tick 1 with PathClear [✕], TakeOtherRoute [✕] and TryRoutes -- attempt failed [status: 1 failure from 3]; tick 10 on route B |
| tree_diagram.png | The full tree, rendered with render_dot_tree |

## Comparison: how the tree reacted, and BT vs FSM

In the normal case the root selector skipped Recharge because the battery was fine, and the Delivery sequence ran its steps in order, with MoveToDestination returning RUNNING for five ticks. With a low battery, the Inverter made Recharge the first branch to succeed, so the robot charged to 100% before it even picked up the parcel. The delivery then ran unchanged, and the mission took 15 ticks instead of 7. With an obstacle, PathClear failed, the Navigate selector fell back to TakeOtherRoute, and the Retry decorator ran the navigation again on route B. The delivery succeeded after 10 ticks, with no change to the rest of the tree.

A behavior tree is easier to extend than an FSM for this robot because each behaviour is a small, independent node and priorities come from the tree's order. In an FSM, adding "low battery" means drawing a new transition out of every state (picking, moving, delivering, returning). In the BT it is one branch at the front of the root selector, re-checked on every tick. New features, such as waiting for a closed door, are added as a new subtree without editing the existing nodes or transitions.
