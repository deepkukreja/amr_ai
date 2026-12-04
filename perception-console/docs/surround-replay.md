# Perception replay

Open **Cameras → Perception replay** to watch the recorded doorway crossing. The scene opens just before the simulated person reaches the route. **Play replay** runs both views on the same timeline. **Jump to crossing** returns to the approach, and the slider can inspect the full sequence.

| Operator question | What the display shows |
| --- | --- |
| Where is the AMR headed? | A robot position and heading symbol on the recorded fixture map, with the scripted route in blue. |
| What is crossing the route? | A person symbol from the Gazebo reference track. It turns amber when its center is within 0.62 m of a scripted route segment. |
| What did the sensors record? | Map-registered LiDAR returns and the synchronized front-camera frame, each from the current replay sample. |

The map is the doorway fixture map. Dark areas outside its known cells remain unknown. The route highlight illustrates a geometric relationship in this replay. The person symbol comes from simulation reference data and the front camera shows the original simulation footage. The recognition comparison uses the camera footage during scoring and links to the scene after the session.

## References and design direction

- **Waymo** documents a simplified rider display and an operator view with camera feeds, a spatial representation, and rewind. This replay uses those interaction principles in the Robot Buildworks console. [Rider screen](https://waymo.com/blog/2019/08/driven-by-waymo-designed-with-trust/) · [Fleet response](https://waymo.com/blog/2024/05/fleet-response/)
- **Tesla** documents a view of detected objects and the road. Tesla’s V15 announcement also describes Reality View as a live generative rendering. The useful pattern here is to make the vehicle, route, and nearby activity legible from one glance. [Model Y manual](https://www.tesla.com/ownersmanual/modely/en_us/GUID-2CB60804-9CEA-4F4B-8B04-09B991368DC5.html) · [Tesla V15 announcement](https://www.youtube.com/watch?v=eNBqkc7V1nU)
- **Xiaomi** describes a world model for multi-view generation and closed-loop evaluation, anchored by 3D scene context. Its reconstruction component uses 3D Gaussians. That direction fits synthetic tests and site reconstruction. For operator evidence, show the measured inputs and explicitly label estimates. [Xiaomi Auto World Model 2.0](https://xiaomiautoworldmodel.github.io/CausalWorldModel/)
- **Cartken** describes remote assistance for AMR edge cases across indoor and outdoor sites. **Nuro** describes visualization and context slicing for engineering inspection. Both motivate a short replay that lets a human check the same event from more than one view. [Cartken teleoperation](https://cartken.com/) · [Nuro Toolkit](https://www.nuro.ai/nuro-toolkit)

## Data contract

Use the [doorway capture](doorway-replay.md) and set `RBW_DOORWAY_CAPTURE` to its `replay.json`. The bridge discovers the optional `fixture-truth.json` alongside it. Each actor position requires a matching Gazebo reference sample within 45 ms of the replay acquisition stamp and a rig position within 0.06 m of the captured pose. Unmatched references leave the actor unavailable. The renderer interpolates scene positions between adjacent valid samples no more than 300 ms apart. The camera and LiDAR keep their original acquisition stamps.

The local capture has a six-frame camera gap starting at 18.0 s. The surround view continues from the recorded pose and LiDAR. The camera panel clears until the first restored frame at 19.2 s.

## Next integration

Use the same view with stamped SLAM, LiDAR and Nav2 plan inputs from the existing observer. Feed the person layer from registered detections with explicit timing and provenance. Exercise the missing-data paths before adding projected camera overlays, then repeat the replay with indoor and outdoor recordings. Keep photoreal reconstruction and generated scenarios available for inspections and offline evaluation.
