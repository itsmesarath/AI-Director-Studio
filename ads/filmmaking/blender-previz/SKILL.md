---
name: blender-previz
description: Plan or build a Blender blockout, camera rehearsal and 3D guide frames for a film before final rendering.
---

# Blender Previsualization

Rehearse difficult staging with simple geometry, fixed landmarks and a consistent scale. Preview opening, midpoint and end from the intended lens. Treat a motion guide as approximate and distinguish planned geometry from a rendered result.

## Rehearsal workflow

- Start from the approved frame rate, aspect ratio and timeline. Use frame 1 through N for N displayed frames in Blender. Convert time boundaries once. Retain the same set origin and scale across cameras.
- Use primitives or approved meshes for silhouettes, a plane or curve for the surface and markers for constraints. Parent a vehicle body to a path follower so yaw can change independently of the tangent. Keep wheels and contact points local to the body.
- Animate one camera per setup. Check target tracking and roll through turns. Rehearse camera only, subject only and combined motion. Inspect the actual output framing for cropping.
- In Studio use Blender Stage for supported cameras, actors, imports and preview frames. Detailed custom paths can require work in Blender. Do not promise that generated footage is physically constrained by a guide.
- When files are requested, preserve user assets and provide an editable scene and a small preview with the frame range and assumptions. For planning alone, describe the blockout and checks.
