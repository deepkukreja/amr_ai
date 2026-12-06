# Perception replay

Open **Cameras → Perception replay** for a view from above and behind the orange-and-cream AMR 100. **Drive replay** shows a blue planned path on a slate road with lane boundaries, a pedestrian crossing and a side junction. The scene source selector opens the campus view with its curbs and sidewalks, the doorway recording, and the read-only ROS stream.

| Source | What drives the view |
| --- | --- |
| Drive replay | A simulation with a car, truck, bus, pedestrian, bicycle, motorcycle, scooter, auto-rickshaw and a shared 3D animal model for the dog, cat and cow. The route and crossing timing match the campus replay. |
| Campus service lane | A **campus simulation** with scripted traffic, a pedestrian, a dog, a cat and a cow. A ring and a text status mark the time the pedestrian overlaps the shown route. |
| Doorway crossing | Opens the shared replay workspace with Map, Surround and Cameras on one timeline. **Jump to crossing** seeks to the first recorded route overlap. |
| ROS stream | The current map, pose, path and ranged detections accepted by the existing observer. It reports when the source or 3D detections are unavailable. |

**Play replay** and the slider control Drive and Campus. Bicycles, motorcycles and scooters share a 3D two-wheeler model in the surround view. Select the two-wheeler count in the scene to see the specific classes in **Objects**. In the doorway workspace, select **Cameras** for the recorded video or turn on **LiDAR** in Surround. The ROS view has its own camera and LiDAR controls.

The [website's AMR 100 page](https://robot-buildworks-website.rbw-site.workers.dev/vehicles/amr-100/) shows an orange-and-cream concept render. The local GLB at `src/local-assets/amr-100-homepage.glb` is its 3D counterpart, based on the compact three-wheel design study with exterior features from the website artwork. It uses metres, +X forward, +Y up, and the rear axle midpoint on the ground as its origin. The optional mesh group `AMR100_CargoBin` is visible in the campus simulation as an illustrated load. A pose marker appears when the model asset is unavailable or a frame describes a different robot.

| Operator question | What the display shows |
| --- | --- |
| Where is the AMR headed? | The robot on the recorded fixture map, with the scripted route shown as a gray ribbon. |
| What is crossing the route? | A person symbol from the Gazebo reference track. It turns amber when its center is within 0.62 m of a scripted route segment. |
| What did the sensors record? | Map-registered LiDAR returns and the synchronized front-camera frame, each from the current replay sample. |

The map is the doorway fixture map. Raised surfaces indicate occupied cells with a uniform display height. Unmarked areas remain unknown. The route highlight illustrates a geometric relationship in this replay. The person symbol comes from simulation reference data and the front camera shows the recorded simulation footage. The recognition comparison uses the camera footage during scoring and links to the scene after the session.

## References and design direction

- **Waymo** documents a simplified rider display and an operator view with camera feeds, a spatial representation, and rewind. This replay uses those interaction principles in the Robot Buildworks console. [Rider screen](https://waymo.com/blog/2019/08/driven-by-waymo-designed-with-trust/) · [Fleet response](https://waymo.com/blog/2024/05/fleet-response/)
- **Tesla FSD v14** uses a raised view of the vehicle, simplified road geometry and a blue path. Drive replay applies that visual hierarchy to the AMR 100, with its color, replay controls and scripted objects. [Pre-Reality View reference](https://www.notateslaapp.com/news/5068/how-teslas-fsd-v15-reality-view-actually-works-video/)
- **Xiaomi** describes a world model for multi-view generation and closed-loop evaluation, anchored by 3D scene context. Its reconstruction component uses 3D Gaussians. That direction fits synthetic tests and site reconstruction. For operator evidence, show the measured inputs and explicitly label estimates. [Xiaomi Auto World Model 2.0](https://xiaomiautoworldmodel.github.io/CausalWorldModel/)
- **Cartken** describes remote assistance for AMR edge cases across indoor and outdoor sites. **Nuro** describes visualization and context slicing for engineering inspection. Both motivate a short replay that lets a human check the same event from more than one view. [Cartken teleoperation](https://cartken.com/) · [Nuro Toolkit](https://www.nuro.ai/nuro-toolkit)

## Data contract

Use the [doorway capture](doorway-replay.md) and set `RBW_DOORWAY_CAPTURE` to its `replay.json`. The bridge discovers the optional `fixture-truth.json` alongside it. Each actor position requires a matching Gazebo reference sample within 45 ms of the replay acquisition stamp and a rig position within 0.06 m of the captured pose. Unmatched references leave the actor unavailable. Map, Surround and Cameras read the latest recorded scene sample at or before the playhead. The camera and LiDAR keep their original acquisition stamps.

The local capture has a six-frame camera gap starting at 18.0 s. The surround view continues from the recorded pose and LiDAR. The camera panel clears until the first restored frame at 19.2 s.

## ROS input

Use the [ROS observer setup](ros-stream-plan.md#running-the-observer) with `--objects-topic /amr/detections_3d` and `RBW_ROS_WORLD_FILE`. Select **ROS stream** or open `/cameras/scene?source=ros`. A calibrated producer supplies named `Detection3DArray` hypotheses. The observer resolves the transform at acquisition time and the bridge checks that the detection layer is still fresh in the current map frame. The scene clears detections independently when their layer expires. A stopped feed clears the entire scene. Native model IDs and simulator truth are kept distinct.

Class meshes use illustrative sizes and nominal orientation. Their horizontal locations come from the registered measurements. An unfamiliar or ambiguous position report, such as a street vendor cart or construction materials, appears as an **Unclassified object** point at its reported location. Registered LiDAR returns and occupancy remain visible independently of that marker. The existing [traffic and animals baseline](https://github.com/deepkukreja/amr_ai/commit/3d4e267f11d37726045ca0b40b742acf0e35d131) covers a broad vocabulary in camera images and reports motorcycles. The surround view uses scooter and auto-rickshaw shapes when the producer supplies those classes explicitly. To put the baseline detections into the live view, run the detector with calibrated depth and stamped transforms and verify it on representative indoor and outdoor captures. The synthetic stream check verifies class rendering and dropout, while detector accuracy is measured separately.

The traffic silhouettes are original mesh models. Continuous surfaces and material regions define the bodywork, glazing, and wheel openings. Contact shadows and a feathered route sit on the same ground plane. These visual details help distinguish classes and convey relative position. Dimensions, orientation and shading in the object models remain illustrative.

Drive and Campus use the same quadruped model for the dog, cat and cow. Each instance is sized to its simulated footprint, with an illustrative height. **Objects** shows the reported species and any detector class score. ROS detections supply positions and display a position marker.

The browser loads the AMR 100 exterior as a static asset and reuses the traffic meshes as objects move. Opening the campus view starts a local simulation. The simulated lane markings and curbs are specific to that scene. Doorway and ROS views build their surroundings from their own occupancy maps. Selecting a recording requests its prepared replay file from the bridge. The checked doorway capture was 3,674,823 bytes for 23.8 seconds of prepared data. Raw recording storage scales with bitrate and recording time. At a constant 2 Mb/s per camera, four cameras would produce about 3.6 GB of compressed video per hour. This example excludes LiDAR, depth and other sensor streams.
