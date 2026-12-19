# Character Identity

In Library, approve one portrait and choose Character Identity. You can also use Ask Director → Tools → Character Identity or type “Open Character Identity for Young Father”.

1. Check the views to render. Shot numbers suggest which opening frames may benefit. Select missing chooses only views with no drafts. Selecting an existing view creates another version.
2. Choose Render to start a local Ideogram 4.6 Dev batch. Each view starts from the approved portrait. Close leaves the batch running. Reopen for progress or pause after a view. Saved drafts survive a pause or failure.
3. For details already visible in the portrait, choose Crop portrait. Adjust the edges and save a draft. This keeps the original pixels and uses no generative model.
4. Click the view to compare it with the portrait. Check face shape, age, body scale, hands, clothing, footwear and which side carries a watch or other accessory. Generative views can invent anatomy or shift an accessory. Choose a version and approve only after review. Unlink withdraws its use while keeping the files.

Automatic Ideogram still prompts can use one approved view when the character is visible, the approved source matches and the required references leave room. A shot number is a suggestion, not a guarantee of inclusion. An existing accepted or manually edited prompt keeps its own reference handling. Switching the portrait hides views belonging to another version. Switching the active view flags stills that recorded it for review. Existing pictures stay in place.

## Local agent

Select Qwen 4 · next message in Ask Director for one text request. This requires local qwen4:35b-a3b and enough free memory. The response shows the model if the reasoning call ran. Direct navigation needs no inference. Image checks, production, automatic routing and saved model preferences stay independent. On a shared GPU, finish image work first. If memory is tight, retry with the usual model.
