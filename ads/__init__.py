"""AI Director Studio: the rebuilt app (see docs/AI_DIRECTOR_STUDIO_PLAN.md).

Milestone 0 is pure code: the project folder (project.py), the links between pictures, stills and clips with the
Next list (links.py), the run log (runlog.py) and the importer that copies an old Continuity Studio project (importer.py).
Nothing here imports ComfyUI, queues anything or touches the old app's files.
"""
VERSION = "0.2.0"  # stamped into every project it saves (project.save: made_with); 0.2.0 has the first-frame list, sizes and sheet lines
