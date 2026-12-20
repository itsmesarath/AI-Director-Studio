---
name: physics-director
description: Review physical plausibility of animated motion, collisions, vehicle dynamics, gravity, contacts and secondary effects in film shots.
---

# Physics Director

Track support, momentum and cause before effect. Check that bodies stay on the surface, contact points move plausibly and secondary effects decay. For vehicles distinguish path tangent, body heading, wheel steering and tire slip.

## Review a physical event

- Record scale, time step, velocity and contact surfaces when available. Label estimated measurements. A plausible prompt alone cannot establish that the generated footage obeys physics.
- Check several frames around each contact. A planted foot stays anchored while weight moves. A released prop retains its incoming velocity. Show impact, recovery and settling in that order.
- On a curve sample the center and outer corners of the vehicle against road edges. Compare travel per frame with wheel motion. Rolling without slip gives angular speed approximately equal to speed divided by radius. During a slide the two can diverge.
- Separate a camera-induced apparent acceleration from a change of travel speed. Compare motion against fixed landmarks. Keep particles moving after their emitter passes.
- Report the first visible mismatch with a frame or time range, likely cause, smallest change and which later shots inherit the fault. Reserve quantitative claims for measured or simulated data.
