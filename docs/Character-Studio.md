# AI 3D Character Studio

Open a project with a shot. In Ask Director, select **3D Character Studio**, or ask “Open 3D Character Studio for S01”. The shot uses the project's aspect ratio and duration. Blender 5.3 renders at 24 fps. FFmpeg and ffprobe are needed for a movie.

## Direct a performance

1. Open a character in the Blender Stage card. Use **Direct with AI** to revise the scene. The Director receives the actor settings, kept cast and motion library. Review the controls before rendering. To add another person, add an actor, change Model to Character and give them a distinct name.
2. Try “Mira, jacket #058a9d, hair bun, height 1.74. Look front. Start surprised then smile. Wave. Forest at sunset, portrait framing, camera push, distance 5.2, lens 44.” For multiple actors specify each name and set the camera focus to the appropriate actor index.
3. Choose a built-in motion or import a performance. Adjust the opening and closing expressions, gaze, blink and strength separately. For walking and running set different start and end positions for travel.
4. Choose **Preview frames** and check headroom, eye line and contact. **Render draft** creates a silent take, opening still and editable Blender scene. Review playback before choosing **Keep both**. A draft alone does not change the cut.
5. On the next shot, ask for the actor by name or use **Reuse cast**. The latest kept appearance for that name in film order supplies the wardrobe, build, height and colors. An adjacent shot in the same scene inherits the previous closing expression and planned end position. Choose the next action explicitly. Check any displacement from imported motion at the cut.

## Bring in body motion

In [RGB MoCap](https://github.com/toyxyz/toyxyz_RGBMocap/blob/main/docs/USER_GUIDE.md#fbx-and-blender) export one SMPL performance as **BVH** with **Generic / Blender** selected. Omit the optional leading T-pose. Choose the file under **RGB MoCap · Body motion**. The file stays in this project. The agent can use it again by name, for example “Use the Hello BVH clip, speed 0.8, no loop, no travel. Start neutral then smile.”

- Each project holds up to 50 clips. The reader accepts ASCII files up to 16 MiB and 7,200 frames. It expects Y up and the Hips body hierarchy. The 3ds Max Biped profile and Native77 have different joint layouts.
- Select Capture under Motion to reuse a clip. Start is measured in seconds. With root travel off, the shot path controls horizontal movement. With it on, keep the shot path stationary to avoid moving twice.
- The built-in stylized character uses 22 body bones. Finger channels are ignored. Facial animation is directed separately. Check foot sliding, hand contact and framing, especially when source and character proportions differ.
- Video tracking takes place outside Studio. No RGB MoCap models or video tracking dependencies are bundled. GLB actors remain separate from this built-in rig.

## A Small Hello

The included test motion was authored synthetically at 30 fps. In S01 Mira waves and changes expression. S02 reuses her saved appearance for a nod. Each .blend contains editable animation, including the character armature. Use the supplied Hello.bvh to try another performance in Studio.
