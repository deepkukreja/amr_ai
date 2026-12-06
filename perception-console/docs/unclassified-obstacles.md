# Unclassified obstacles and camera assistance

The robot uses measured free space and obstacles to decide where it can move. An optional small vision-language model can look at the camera image when the robot is held and describe what may be blocking it. The operator sees the scene description beside the robot's reported status and may use it to decide whether to wait, arrange clearance or assist.

| Job | Input and output |
| --- | --- |
| Mark obstacles and plan | Registered LiDAR or depth updates the navigation costmap. Nav2 can propose a path around the blockage when the known free space fits the loaded footprint and turning envelope. |
| Stop and hold | Local protective logic handles crossing or close geometry independently of the planner. Sensor loss and unknown space retain their own states. Motion authority sits with the local supervisor and the applicable protective hardware. |
| Explain the scene | An optional model receives the event's time-aligned camera frame, with a wider view when helpful. It can suggest “possible vendor cart,” “stack of materials,” or “unable to identify.” The suggestion stays attached to that event and image. |

An occupation report can remain valid after its class label expires. The planner uses fresh geometric observations to confirm clearance. A suggested object name, a model timeout and a visually empty frame have no motion authority. A held robot requests operator assistance if it cannot establish an allowed detour.

For a measured warehouse or campus deployment, start with the existing detector for recurring objects and use the small model on unfamiliar, persistent obstructions. A street vendor beside a cart is a useful test because the camera may explain the cart while LiDAR and the local stop still account for activity around it. A low or overhanging material pile is a separate test of sensor coverage. [Nav2 obstacle layer](https://docs.nav2.org/jazzy/configuration_and_development/configuration_guide/core_servers/costmap_2d/costmap_plugins/obstacle/) · [Nav2 Collision Monitor](https://docs.nav2.org/jazzy/configuration_and_development/configuration_guide/core_servers/collision_monitor/configuring_collision_monitor_node/)

## Evaluate a small model on saved events

Compare a compact candidate such as [SmolVLM-256M-Instruct](https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct) with the existing detector and with the camera alone. Use held-out vendor, pallet, stacked materials, crossing and clear examples from the intended camera height. Include shadows, occlusion, glare and unfamiliar objects. Track correct and misleading explanations, the ability to abstain, time to result, memory and whether the operator can resolve the event faster. Inject wrong, stale and missing descriptions and check that the navigation outcome is identical.

The first integration should be read-only. A result contains an event ID, capture timestamp, source, model revision and either a short description or an unavailable state. Drop mismatched, late or malformed results. Bench the model on the intended compute budget before running it alongside navigation.

## Gazebo verification

Use a built [guarded simulation checkout](https://github.com/deepkukreja/robot-buildworks-simulation/tree/4406eaa1d865d2c42740c13c8a1b68d7d2bf310d) and its warehouse map. The trials used ROS 2 Jazzy and Gazebo Harmonic with camera processing disabled. Use unused loopback domains and run the trials sequentially.

```sh
source /opt/ros/jazzy/setup.bash
source "$SIM/install/setup.bash"
map="$SIM/maps/guarded_small_warehouse/nav2_map.yaml"
python3 "$SIM/src/control/rlai_motion_supervisor/scripts/verify_route_scenario.py" \
  --scenario nominal --domain 101 --map "$map" --out /tmp/rbw-detour \
  --loopback-udp --dynamic-obstacle --scan-occlusion --remove-dynamic-obstacle --reenter-cleared-space
python3 perception-console/ros/check_unclassified_obstacles.py \
  --domain 100 --map "$map" --out /tmp/rbw-obstacle-check
```

The first run inserts an unlabelled box while the robot is moving. It compares the original and updated paths, scores the executed path against padded clearance and tests a new explicit goal after LiDAR confirms removal. The second runs the installed Collision Monitor and Nav2 planner against Gazebo LiDAR. It checks a crossing, an exact goal covered by a materials box, and the guarded stop. The monitor's filtered velocity goes to a test subscriber. In the moving case, a test adapter latches the simulation's existing local software stop when the monitor reports the crossing.

In the observed detour run, the first measured clear replacement path arrived at 0.653 simulation seconds after box appearance. The observed global costmap marked the box after 1.117 simulation seconds. The executed path kept at least 0.123 m of sampled conservative clearance around the padded footprint. After the obstacle cleared, the robot stayed idle until a new explicit goal was admitted and reached the former obstacle area.

The crossing monitor reduced a 0.20 m/s test command to zero. With the guarded motion test adapter enabled, the moving simulated robot reached confirmed standstill 0.68 simulation seconds after the observed stop state, with 0.381 m minimum sampled conservative clearance around the padded footprint. The stop stayed latched after the cylinder left. For the materials box, the planner returned `GOAL_OCCUPIED` with an empty path. Once a fresh scan cleared the goal, the same request returned a 24-pose path.

The successful WSL runs used Gazebo Sim 8.14 with explicit EGL headless rendering for the private simulator and the installed mesh package parent on `GZ_SIM_RESOURCE_PATH`. An earlier headless attempt timed out at the clock readiness gate before any goal was sent.

These are simulation measurements. The blocked-goal test concerns an exact occupied destination. Hardware stopping distances, coverage around low or high objects, and operation of the advisory model require independent validation.
