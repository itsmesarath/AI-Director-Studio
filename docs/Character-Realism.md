# Character realism · Anime-Realistic

Open a shot with a kept Blender Stage take and its matching opening. Use a locked camera, Studio character actors and a 24 fps shot. Start in the Director with either request.

> Cinematic character realism S01, Anime-Realistic, five poses, seed 7391. Direction: A cedar forest after rainfall with a bright path across the foreground.

> Cinematic character realism S01, Anime-Realistic, realistic portraits with H3, five poses, seed 7391. Direction: A cedar forest after rainfall with a bright path across the foreground.

**Exact rig timing** animates the character models directly. **Guide H3** can use photographic casting references to reinterpret each pose. Choose **Look test** before rendering a draft if you want to inspect the opening. Use the same seed and directions to reuse identical inputs. The opening and take remain drafts until explicitly kept.

## Directing the cast

In **Cinematic character realism**, switch features individually. You can also add “without gaze”, “without balance”, “without reaction” or “without proportions” to the request.

- **Facial proportions** reduces the enlarged head and eye shapes while preserving the declared height. It is a stylized adjustment.
- **Weight shifts** shifts the upper body over the planted feet during stationary performances. Walk, run and motion capture retain their existing movement.
- **Partner gaze** uses the relative position, height and heading of two actors to coordinate eye and head movement. Characters facing away will not turn all the way around. Eye contact is approximate.
- **Reaction timing** delays the response to a partner's wave and eases toward the character's existing final expression. Choose different starting and ending expressions in Blender to see the change.
- **Ideogram portraits + H3** needs one or two distinct approved Library references matching the actors’ original reconstruction hashes. Portrait thumbnails link to the full images. The separate Character refinement panel controls fine facial details, fingers, hair, costume and light.

## Portrait workflow

The installed H3 first-frame model receives painted guides. Ideogram 4.6 creates a full-length photographic interpretation of each approved character and redraws selected frames using the Blender image for staging and the photographs for identity. Cast order stays linked to the source image hash when the characters swap sides. H3 animates those finished frames. Photographs stay separate from the approved library originals.

A wave check compares the expected raised forearm area with the opening on locked shots. When the region barely changes, Studio asks Ideogram to edit the anime frame using the Blender pose and the arm’s position relative to the other actor. If there is still no visible change on the expected side, it stops before H3. This check is specific to the built-in wave. Use **Compare Blender and Ideogram poses** to inspect the guides. Review fingers, clothing, scale and eyelines in **Compare motion frame by frame**. Motion overlap measures the location and timing of changes and cannot certify identity or facial accuracy.

For the comparison in The Dry Side, the new shots use a separate project, Multi-view - The Dry Side Cast. The source film is untouched.

