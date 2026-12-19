# Autonomous Ideogram optimization

Ask the Studio agent “Optimize S07” or open a shot in Studio and choose **Optimize with Ideogram**. This mode handles the opening still of one shot. It uses the film's automatic direction, approved references and local vision reviewer. For an explicitly edited prompt, keep using the normal still controls.

## Before rendering

Review the camera, light and reference thumbnails, then select a maximum of one to four drafts. The default is two. Confirm with the Optimize button. A shot without an opening spends one draft on its baseline. Reviewing an existing image does not spend the budget. A known match, an intentional decision or an uncertain result alone will not trigger a retry. Resolve missing references, predictive warnings and placement problems first.

The optimizer checks the first instant. It can change camera framing, blocking, gaze, lighting, environment, relative height, wardrobe, props, contact and opening state. Approved art direction adds focus, palette and texture checks. The reviewer identifies the problem. The Studio constructs retry instructions from the shot plan and a limited set of corrections. Review prose is never copied into a generation prompt.

## During the run

After each draft the Studio checks the new image. It keeps the seed and reference order fixed for the test. Only a clear gain with no lost matches and no new discrepancies can displace the current choice. The next test starts with the strongest prompt so far. The optimizer tries at most two alternatives per remaining issue and stops at the selected budget, on repeated output, on changed inputs or when further changes need human judgment.

Closing the panel leaves the job running. Stop after current step lets a queued render or review finish. Reopen Image Director to see progress. The most recent loop is available from its shot. A restart stops further retries. Check Runs for any in-flight drafts.

## Reviewing the outcome

Use the version buttons to compare pictures. Expand a prompt change to see the exact instruction, seed and whether the comparison contributed to learning. A recommendation can still contain warnings. A reviewer can mistake anatomy, wetness, framing or occluded details. The optimizer never approves a version, overwrites direction, or changes the edit.

If continuity learning is enabled, comparable tests can influence which variant the Studio tries first on this same shot and setup. The comparison needs the same seed, ordered image hashes and a recorded baseline caption. A missing baseline, including an older imported version, can still be compared visually but does not teach a prompt preference. Repeating an identical test is counted once in recent history. Learning stays in the film cache. Pausing continuity learning disables reading and updating the preference scores.
