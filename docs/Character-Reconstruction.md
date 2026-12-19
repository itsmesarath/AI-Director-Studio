# AI character reconstruction

## Reconstruct the cast

In Library, approve a clear image of each person. A full-length front view with one person, visible shoes and a simple background works best. Enter the height in centimetres and link the people to a shot. The Studio can work from a portrait, but proportions and unseen clothing need review.

In **Ask Director**, try this request using the names and shot number from your film.

> Reconstruct both characters for S01. Little Girl waves and Young Father nods. Forest in daylight, locked camera, distance 4.8.

The Director measures the approved images with local vision. It uses the Library heights and fits a stylized Blender character to each person. A missing height starts at 1.70 m. Check the estimated measurements before rendering.

## Refine one actor

Open **3D Character Studio**, expand an actor and select the approved person beside the thumbnail. **Reconstruct from image** replaces that actor's appearance while keeping their action and timing. It runs a new fit, so save any preferred design first.

- **Face, fit and accessories** lets you change head scale, face width, eye spacing, glasses, facial hair, sleeves, lower clothing, footwear, watch, backpack and scarf.
- Choose **Direct with AI** for changes such as “Give Young Father glasses. Keep both actors, all other wardrobe, the action and all camera parameters unchanged.”
- Use **Preview frames** and **Render draft** to check motion and contact. **Keep both** selects the take and opening still and makes its cast available for reuse. Approved Library images stay unchanged.
- For another shot, ask to reconstruct the same named person. Studio reuses the kept design when its name and image fingerprint match. To measure again, ask for a fresh reconstruction or use **Reconstruct from image**.

## What the fit can reproduce

The model estimates visible features and the renderer builds editable three-dimensional geometry on a 22-bone rig. The fit is an interpretation from one view. It approximates facial likeness, hidden surfaces, fabric and colors. Check skirt movement, hair and accessory contact during broad gestures. This version does not simulate cloth or recover a full scanned mesh.

The **Character Reconstruction - After the Rain** demo uses copies of two approved images from *The Dry Side*. The four-second silent export contains 96 frames at 24 fps. Its Blender file contains the two rigs and their animation.
